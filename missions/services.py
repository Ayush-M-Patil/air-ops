"""The ONLY place the pages ask for schedules, re-plans and comparisons.

Powered by Google OR-Tools CP-SAT via ``missions/scheduler.py``.
All existing public function signatures and return formats are preserved so the
Django pages, templates, approvals, analytics, simulation, and weather modules
work without modification.
"""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import json

from . import scheduler

STRATEGIES = {
    "right_shift": "Right shift",
    "affected_only": "Affected only",
    "full": "Re-plan from scratch",
    "stable": "Stable re-plan",
}
SAMPLE_FILES = ("right_shift", "affected_only", "full", "balanced", "stable")
WEIGHT_STOPS = (0, 25, 50, 75, 100)


@lru_cache(maxsize=16)
def _cached_baseline(mission_json: str):
    return scheduler.solve_baseline(json.loads(mission_json))


def _baseline_from_file(mission):
    """Build schedule dict from a mission's premade baseline array, if needed."""
    tasks = {t["id"]: t for t in mission["tasks"]}
    return {
        "solver": "premade",
        "status": "PREMADE",
        "dropped": [],
        "assignments": [
            {
                "task": a["task"],
                "resource": a["resource"],
                "start": a["start"],
                "end": a["start"] + tasks[a["task"]]["duration"],
            }
            for a in mission.get("baseline", [])
            if a["task"] in tasks
        ],
    }


def baseline_schedule(mission):
    """Generate the initial baseline schedule using the OR-Tools CP-SAT solver."""
    key = json.dumps(mission, sort_keys=True, default=str)
    return deepcopy(_cached_baseline(key))


def scenarios(mission):
    """Scenario library with availability flag (all solver-supported scenarios are ready)."""
    out = []
    for s in mission.get("scenarios", []):
        ready = bool(scheduler.normalize_scenario(mission, s))
        out.append({**s, "available": ready})
    return out


def get_scenario(mission, scenario_id):
    return next((s for s in scenarios(mission) if s["id"] == scenario_id), None)


def replan(mission, scenario_id, strategy, weight=100):
    """Apply the selected scenario disruption and re-plan using OR-Tools CP-SAT."""
    if strategy not in STRATEGIES:
        return None
    scenario = get_scenario(mission, scenario_id)
    if scenario is None:
        return None

    weight = max(0, min(100, int(weight)))
    previous = baseline_schedule(mission)
    raw = scheduler.solve_reschedule(
        mission=mission,
        previous_schedule=previous,
        scenario=scenario,
        strategy=strategy,
        weight=weight,
    )

    known_task_ids = {t["id"] for t in mission.get("tasks", [])}
    added_by_id = {t["id"]: t for t in raw.get("added_tasks", [])}

    # Separate tasks known to mission["tasks"] from newly injected urgent tasks so
    # untouched Django views/templates/JS never hit KeyError on unknown task IDs.
    ui_assignments = []
    urgent_tasks = []
    for a in raw["assignments"]:
        tid = a["task"]
        if tid in known_task_ids:
            ui_assignments.append(a)
        elif tid in added_by_id:
            meta = added_by_id[tid]
            urgent_tasks.append({
                "task": tid,
                "name": meta.get("name", tid),
                "resource": a["resource"],
                "start": a["start"],
                "end": a["end"],
                "duration": meta.get("duration"),
                "deadline": meta.get("deadline"),
                "priority": meta.get("priority"),
                "status": "scheduled",
            })

    ui_dropped = []
    for tid in raw["dropped"]:
        if tid in known_task_ids:
            ui_dropped.append(tid)
        elif tid in added_by_id:
            meta = added_by_id[tid]
            urgent_tasks.append({
                "task": tid,
                "name": meta.get("name", tid),
                "resource": None,
                "start": None,
                "end": None,
                "duration": meta.get("duration"),
                "deadline": meta.get("deadline"),
                "priority": meta.get("priority"),
                "status": "dropped",
            })

    note = f"Solved with OR-Tools CP-SAT ({STRATEGIES[strategy]}"
    if strategy == "stable":
        note += f", weight={weight}"
    note += f"). Status: {raw['status']}."
    if urgent_tasks:
        summary = ", ".join(
            f"{u['task']} ({u['resource']} {u['start']}-{u['end']}h)" if u["status"] == "scheduled" else f"{u['task']} (dropped)"
            for u in urgent_tasks
        )
        note += f" Urgent task(s) scheduled inside solver: {summary}."

    return {
        "solver": raw["solver"],
        "status": raw["status"],
        "note": note,
        "assignments": ui_assignments,
        "dropped": ui_dropped,
        "urgent_tasks": urgent_tasks,
        "disruption": raw.get("disruption", []),
        "metrics": raw.get("metrics", {}),
    }


def compare(mission, old, new):
    """Compare two schedules: changed/dropped tasks, shift hours, reassignments, and stability score."""
    tasks = {t["id"]: t for t in mission.get("tasks", [])}
    new_by = {a["task"]: a for a in new.get("assignments", [])}

    changed = []
    shift = 0.0
    total = 0
    reassigned = 0
    dropped_count = 0

    for o in old.get("assignments", []):
        total += 1
        tid = o["task"]
        t_name = tasks.get(tid, {}).get("name", tid)
        n = new_by.get(tid)
        frm = {"resource": o["resource"], "start": o["start"]}
        if n is None:
            dropped_count += 1
            changed.append({"task": tid, "name": t_name, "from": frm, "to": None})
        else:
            res_moved = n["resource"] != o["resource"]
            time_diff = abs(n["start"] - o["start"])
            if res_moved or time_diff > 1e-9:
                shift += time_diff
                if res_moved:
                    reassigned += 1
                changed.append({
                    "task": tid,
                    "name": t_name,
                    "from": frm,
                    "to": {"resource": n["resource"], "start": n["start"]},
                })

    score = round(100 * (1 - len(changed) / total)) if total else 100
    return {
        "changed": changed,
        "changed_count": len(changed),
        "total": total,
        "total_shift_hours": round(shift, 2),
        "reassigned_count": reassigned,
        "dropped_count": dropped_count,
        "stability_score": score,
    }


def delay_kpis(mission, schedule):
    """Calculate total lateness, missed deadlines, dropped count, and scheduled count."""
    tasks = {t["id"]: t for t in mission.get("tasks", [])}
    urgent_by = {u["task"]: u for u in schedule.get("urgent_tasks", [])}

    late = []
    seen = set()
    for a in schedule.get("assignments", []):
        tid = a["task"]
        seen.add(tid)
        task = tasks.get(tid) or urgent_by.get(tid)
        if not task or "deadline" not in task or task["deadline"] is None:
            continue
        late.append(max(0.0, float(a["end"]) - float(task["deadline"])))

    dropped = len(schedule.get("dropped", []))
    for u in schedule.get("urgent_tasks", []):
        if u["task"] in seen:
            continue
        if u.get("status") == "scheduled" and u.get("deadline") is not None and u.get("end") is not None:
            late.append(max(0.0, float(u["end"]) - float(u["deadline"])))
        elif u.get("status") == "dropped":
            dropped += 1

    scheduled = len(schedule.get("assignments", []))
    return {
        "total_delay": round(sum(late), 2),
        "missed": sum(1 for x in late if x > 1e-9),
        "dropped": dropped,
        "scheduled": scheduled,
        "total_tasks": len(mission.get("tasks", [])),
    }


def tradeoff(mission, scenario_id, before):
    """Numbers for the trade-off chart: the stable strategy at each slider position."""
    rows = []
    for w in WEIGHT_STOPS:
        s = replan(mission, scenario_id, "stable", w)
        if s is None:
            return []
        d = compare(mission, before, s)
        k = delay_kpis(mission, s)
        rows.append({
            "weight": w,
            "moved": d["changed_count"],
            "delay": k["total_delay"],
            "missed": k["missed"],
            "dropped": k["dropped"],
            "stability": d["stability_score"],
        })
    return rows
