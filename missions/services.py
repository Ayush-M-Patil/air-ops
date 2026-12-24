"""The ONLY place the pages ask for schedules, re-plans and comparisons.

RIGHT NOW these functions return hand-made SAMPLE data from /data/samples so the screens can be
built. When the team's solver is ready, replace the bodies of replan(), compare() and delay_kpis()
with calls to their code. The pages and templates do not change.
"""
import json

from django.conf import settings

STRATEGIES = {
    "right_shift": "Right shift",
    "affected_only": "Affected only",
    "full": "Re-plan from scratch",
    "stable": "Stable re-plan",
}
SAMPLE_FILES = ("right_shift", "affected_only", "full", "balanced", "stable")   # sample files per scenario
WEIGHT_STOPS = (0, 25, 50, 75, 100)                                             # slider positions


def _sample_path(mission_id, scenario_id, key):
    return settings.AIROPS_SAMPLES_DIR / mission_id / f"{scenario_id}_{key}.json"


def _file_key(strategy, weight):
    """Which sample file stands in for a strategy. The stable strategy depends on the slider."""
    if strategy == "stable":
        if weight >= 75:
            return "stable"
        if weight >= 25:
            return "balanced"
        return "full"
    return strategy


def baseline_schedule(mission):
    """The approved plan before the disruption (from the mission file)."""
    tasks = {t["id"]: t for t in mission["tasks"]}
    return {
        "solver": "premade", "status": "PREMADE", "dropped": [],
        "assignments": [
            {"task": a["task"], "resource": a["resource"], "start": a["start"],
             "end": a["start"] + tasks[a["task"]]["duration"]}
            for a in mission["baseline"]
        ],
    }


def scenarios(mission):
    """Scenario library with a flag: are sample results available for it yet?"""
    out = []
    for s in mission.get("scenarios", []):
        ready = all(_sample_path(mission["id"], s["id"], k).exists() for k in SAMPLE_FILES)
        out.append({**s, "available": ready})
    return out


def get_scenario(mission, scenario_id):
    return next((s for s in scenarios(mission) if s["id"] == scenario_id), None)


def replan(mission, scenario_id, strategy, weight=100):
    """SAMPLE: returns a ready-made schedule. Later: call the solver with the disruption applied."""
    if strategy not in STRATEGIES:
        return None
    path = _sample_path(mission["id"], scenario_id, _file_key(strategy, weight))
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def compare(mission, old, new):
    """TEMPORARY stand-in for the team's compare(): which tasks moved or were dropped, and a stability score."""
    tasks = {t["id"]: t for t in mission["tasks"]}
    new_by = {a["task"]: a for a in new["assignments"]}
    changed, shift, total = [], 0.0, 0
    for o in old["assignments"]:
        total += 1
        n = new_by.get(o["task"])
        frm = {"resource": o["resource"], "start": o["start"]}
        if n is None:                                    # the task is no longer scheduled
            changed.append({"task": o["task"], "name": tasks[o["task"]]["name"], "from": frm, "to": None})
        elif n["resource"] != o["resource"] or abs(n["start"] - o["start"]) > 1e-9:
            shift += abs(n["start"] - o["start"])
            changed.append({"task": o["task"], "name": tasks[o["task"]]["name"], "from": frm,
                            "to": {"resource": n["resource"], "start": n["start"]}})
    score = round(100 * (1 - len(changed) / total)) if total else 100
    return {"changed": changed, "changed_count": len(changed), "total": total,
            "total_shift_hours": round(shift, 2), "stability_score": score}


def delay_kpis(mission, schedule):
    """TEMPORARY stand-in for the team's metrics: total lateness, missed deadlines, dropped tasks."""
    tasks = {t["id"]: t for t in mission["tasks"]}
    late = [max(0.0, a["end"] - tasks[a["task"]]["deadline"]) for a in schedule["assignments"]]
    return {"total_delay": round(sum(late), 2), "missed": sum(1 for x in late if x > 1e-9),
            "dropped": len(schedule.get("dropped", []))}


def tradeoff(mission, scenario_id, before):
    """Numbers for the trade-off chart: the stable strategy at each slider position."""
    rows = []
    for w in WEIGHT_STOPS:
        s = replan(mission, scenario_id, "stable", w)
        if s is None:
            return []
        d, k = compare(mission, before, s), delay_kpis(mission, s)
        rows.append({"weight": w, "moved": d["changed_count"], "delay": k["total_delay"], "missed": k["missed"]})
    return rows