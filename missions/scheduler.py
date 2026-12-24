"""OR-Tools CP-SAT scheduling and stable rescheduling engine for AirOps.

Pure Python + OR-Tools (no Django dependency) so it can be used both inside the
Django application (via ``missions/services.py``) and standalone in tests/scripts.
"""
from __future__ import annotations

from copy import deepcopy
from fractions import Fraction
import math
import time
from typing import Any

from ortools.sat.python import cp_model


STRATEGIES = ("right_shift", "affected_only", "full", "stable")
DEFAULT_TIME_LIMIT_SECONDS = 2.0
NUM_SEARCH_WORKERS = 1  # deterministic, reproducible schedules across calls


def _choose_scale(values: list[float], min_scale: int = 2, max_scale: int = 60) -> int:
    """Choose a small integer time scale that represents all fractional hours exactly."""
    scale = min_scale
    for val in values:
        if val is None:
            continue
        frac = Fraction(str(float(val))).limit_denominator(max_scale)
        denom = max(1, frac.denominator)
        scale = math.lcm(scale, denom)
        if scale >= max_scale:
            return max_scale
    return scale


def _to_ticks(hours: float, scale: int) -> int:
    return int(round(float(hours) * scale))


def _from_ticks(ticks: int, scale: int) -> int | float:
    val = ticks / scale
    if abs(val - round(val)) < 1e-9:
        return int(round(val))
    return round(val, 4)


def _baseline_map(baseline: dict[str, Any] | list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    """Return {task_id: {"task", "resource", "start", ...}} from either a schedule dict or list."""
    if not baseline:
        return {}
    if isinstance(baseline, dict):
        items = baseline.get("assignments", [])
    else:
        items = baseline
    return {a["task"]: dict(a) for a in items if "task" in a}


def _intervals_overlap(s1: float, e1: float, s2: float, e2: float) -> bool:
    return s1 < e2 - 1e-9 and e1 > s2 + 1e-9


def _collect_resource_outages(resource: dict[str, Any], horizon: float) -> list[tuple[float, float]]:
    """Collect all unavailable intervals [start, end) for a resource."""
    outages: list[tuple[float, float]] = []
    status = str(resource.get("status", "AVAILABLE")).upper()
    if status != "AVAILABLE":
        outages.append((0.0, horizon))
        return outages

    avail_from = float(resource.get("available_from", 0.0) or 0.0)
    avail_until = resource.get("available_until")
    if avail_from > 1e-9:
        outages.append((0.0, min(horizon, avail_from)))
    if avail_until is not None:
        avail_until_f = float(avail_until)
        if avail_until_f < horizon - 1e-9:
            outages.append((max(0.0, avail_until_f), horizon))

    for key in ("outages", "breakdowns"):
        for w in resource.get(key, []):
            start = max(0.0, float(w.get("from", 0.0)))
            end = min(horizon, float(w.get("to", horizon)))
            if end > start + 1e-9:
                outages.append((start, end))
    return outages


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not intervals:
        return []
    ordered = sorted((s, e) for s, e in intervals if e > s)
    merged = [ordered[0]]
    for s, e in ordered[1:]:
        ps, pe = merged[-1]
        if s <= pe:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def _infer_resource_id(mission: dict[str, Any], scenario: dict[str, Any]) -> str | None:
    if scenario.get("resource"):
        return scenario["resource"]
    title = str(scenario.get("title", "")).lower()
    for r in mission.get("resources", []):
        if r["id"].lower() in title or r.get("name", "").lower() in title:
            return r["id"]
    resources = mission.get("resources", [])
    return resources[1]["id"] if len(resources) > 1 else (resources[0]["id"] if resources else None)


def _infer_task_id(mission: dict[str, Any], scenario: dict[str, Any]) -> str | None:
    if scenario.get("task") and isinstance(scenario["task"], str):
        return scenario["task"]
    title = str(scenario.get("title", "")).lower()
    for t in mission.get("tasks", []):
        if t.get("name", "").lower() in title:
            return t["id"]
    # Fallback heuristic for evacuation/medical-style titles
    for keyword in ("evacuation", "medical", "cargo", "survey", "fuel"):
        if keyword in title:
            for t in mission.get("tasks", []):
                if keyword in t.get("name", "").lower():
                    return t["id"]
    tasks = mission.get("tasks", [])
    return tasks[-1]["id"] if tasks else None


def normalize_scenario(mission: dict[str, Any], scenario: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize a scenario dict into a list of concrete disruption dicts.

    Supports both explicit scenario fields and compact scenario headers (such as
    in ``patrol_rotation.json`` and ``supply_convoy.json`` where only ``type``
    and ``title`` are given).
    """
    if not scenario:
        return []
    if scenario.get("disruptions"):
        result: list[dict[str, Any]] = []
        for sub in scenario["disruptions"]:
            result.extend(normalize_scenario(mission, sub))
        return result

    horizon = float(mission.get("horizon_hours", 12))
    raw_type = str(scenario.get("type", "")).strip().lower()

    if "breakdown" in raw_type or "outage" in raw_type or raw_type == "resource_breakdown":
        res_id = _infer_resource_id(mission, scenario)
        if not res_id:
            return []
        start = float(scenario.get("from", 2.0))
        end = float(scenario.get("to", min(horizon, 7.0)))
        return [{"kind": "resource_breakdown", "resource": res_id, "from": start, "to": end}]

    if "delay" in raw_type or raw_type == "mission_delay":
        task_id = _infer_task_id(mission, scenario)
        if not task_id:
            return []
        d: dict[str, Any] = {
            "kind": "mission_delay",
            "task": task_id,
            "delay": float(scenario.get("delay", 1.5)),
        }
        if "earliest_start" in scenario:
            d["earliest_start"] = float(scenario["earliest_start"])
        if "duration_delta" in scenario:
            d["duration_delta"] = float(scenario["duration_delta"])
        return [d]

    if "urgent" in raw_type or "new" in raw_type or raw_type in ("urgent_mission", "new_urgent_mission"):
        raw_task = scenario.get("urgent_task") or (
            scenario.get("task") if isinstance(scenario.get("task"), dict) else None
        )
        if raw_task:
            urgent = dict(raw_task)
            urgent.setdefault("id", "U1")
            urgent.setdefault("name", scenario.get("title", "Urgent mission"))
            urgent.setdefault("duration", 2.0)
            urgent.setdefault("earliest_start", 2.0)
            urgent.setdefault("deadline", min(horizon, float(urgent["earliest_start"]) + float(urgent["duration"]) + 2.0))
            urgent.setdefault("priority", 5)
        else:
            existing_ids = {t["id"] for t in mission.get("tasks", [])}
            urgent_id = "U1"
            idx = 1
            while urgent_id in existing_ids:
                idx += 1
                urgent_id = f"U{idx}"
            urgent = {
                "id": urgent_id,
                "name": scenario.get("title", "Urgent medical flight"),
                "duration": 2.0,
                "earliest_start": 2.0,
                "deadline": min(horizon, 6.0),
                "priority": 5,
            }
        return [{"kind": "urgent_mission", "task_data": urgent}]

    if "early" in raw_type or "return" in raw_type or "reduced" in raw_type or "availability" in raw_type:
        res_id = _infer_resource_id(mission, scenario)
        if not res_id:
            return []
        if "available_until" in scenario:
            until = float(scenario["available_until"])
        elif "return_at" in scenario:
            until = float(scenario["return_at"])
        elif "from" in scenario:
            until = float(scenario["from"])
        else:
            until = horizon / 2.0
        return [{"kind": "early_return", "resource": res_id, "available_until": until}]

    # Fallback: infer from explicit keys if type label is custom
    if "resource" in scenario and "from" in scenario and "to" in scenario:
        return [{
            "kind": "resource_breakdown",
            "resource": scenario["resource"],
            "from": float(scenario["from"]),
            "to": float(scenario["to"]),
        }]
    if "resource" in scenario and ("available_until" in scenario or "return_at" in scenario):
        until = float(scenario.get("available_until", scenario.get("return_at")))
        return [{"kind": "early_return", "resource": scenario["resource"], "available_until": until}]
    if "task" in scenario and "delay" in scenario:
        return [{"kind": "mission_delay", "task": scenario["task"], "delay": float(scenario["delay"])}]

    return []


def apply_disruptions(
    mission: dict[str, Any],
    disruptions: list[dict[str, Any]],
    previous: dict[str, Any] | list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], set[str], list[dict[str, Any]]]:
    """Return a modified mission copy with disruptions applied, plus affected and added task records."""
    m = deepcopy(mission)
    horizon = float(m.get("horizon_hours", 12))
    prev_by = _baseline_map(previous if previous is not None else m.get("baseline"))
    tasks_by = {t["id"]: t for t in m.get("tasks", [])}
    resources_by = {r["id"]: r for r in m.get("resources", [])}

    affected: set[str] = set()
    added_tasks: list[dict[str, Any]] = []

    for d in disruptions:
        kind = d.get("kind")

        if kind == "resource_breakdown":
            res_id = d["resource"]
            out_from = float(d["from"])
            out_to = float(d["to"])
            res = resources_by.get(res_id)
            if res is not None:
                res.setdefault("outages", []).append({"from": out_from, "to": out_to})
            for tid, prev in prev_by.items():
                if tid not in tasks_by:
                    continue
                if prev["resource"] != res_id:
                    continue
                dur = float(tasks_by[tid]["duration"])
                p_start = float(prev["start"])
                if _intervals_overlap(p_start, p_start + dur, out_from, out_to):
                    affected.add(tid)

        elif kind == "early_return":
            res_id = d["resource"]
            until = float(d["available_until"])
            res = resources_by.get(res_id)
            if res is not None:
                current_until = res.get("available_until")
                res["available_until"] = until if current_until is None else min(float(current_until), until)
            for tid, prev in prev_by.items():
                if tid not in tasks_by:
                    continue
                if prev["resource"] != res_id:
                    continue
                dur = float(tasks_by[tid]["duration"])
                p_start = float(prev["start"])
                if p_start + dur > until + 1e-9:
                    affected.add(tid)

        elif kind == "mission_delay":
            tid = d["task"]
            task = tasks_by.get(tid)
            if task is None:
                continue
            prev = prev_by.get(tid)
            base_start = float(prev["start"]) if prev is not None else float(task.get("earliest_start", 0.0))
            if "earliest_start" in d:
                new_es = max(float(task.get("earliest_start", 0.0)), float(d["earliest_start"]))
            else:
                new_es = max(float(task.get("earliest_start", 0.0)), base_start + float(d.get("delay", 0.0)))
            task["earliest_start"] = new_es
            if "duration_delta" in d:
                task["duration"] = max(0.0, float(task["duration"]) + float(d["duration_delta"]))
            # Allow a delayed task whose earliest finish exceeds the horizon to run late instead of vanishing
            if "latest_end" not in task and new_es + float(task["duration"]) > horizon + 1e-9:
                task["allow_overrun"] = True
            affected.add(tid)

        elif kind == "urgent_mission":
            urgent = deepcopy(d["task_data"])
            uid = urgent["id"]
            if uid in tasks_by:
                # Elevate existing task to urgent
                existing = tasks_by[uid]
                existing["priority"] = max(int(existing.get("priority", 1)), int(urgent.get("priority", 5)))
                if "deadline" in urgent:
                    existing["deadline"] = min(float(existing.get("deadline", horizon)), float(urgent["deadline"]))
                if "earliest_start" in urgent:
                    existing["earliest_start"] = float(urgent["earliest_start"])
                affected.add(uid)
            else:
                m.setdefault("tasks", []).append(urgent)
                tasks_by[uid] = urgent
                added_tasks.append(deepcopy(urgent))
                affected.add(uid)

    # Propagate affected status to precedence descendants
    changed = True
    while changed:
        changed = False
        for t in m.get("tasks", []):
            preds = t.get("predecessors") or t.get("depends_on") or []
            if t["id"] not in affected and any(p in affected for p in preds):
                affected.add(t["id"])
                changed = True

    return m, affected, added_tasks


def _eligible_resources(task: dict[str, Any], resources: list[dict[str, Any]]) -> list[str]:
    required = task.get("required_resource")
    if required:
        return [r["id"] for r in resources if r["id"] == required]
    allowed = task.get("allowed_resources")
    req_type = task.get("resource_type")
    out = []
    for r in resources:
        if allowed is not None and r["id"] not in allowed:
            continue
        if req_type is not None and str(r.get("type", "")).upper() != str(req_type).upper():
            continue
        out.append(r["id"])
    return out


def _is_slot_valid(
    res_id: str,
    start_t: int,
    end_t: int,
    outages_ticks: dict[str, list[tuple[int, int]]],
    max_end_t: int,
    earliest_t: int,
) -> bool:
    if start_t < earliest_t or end_t > max_end_t:
        return False
    for os_t, oe_t in outages_ticks.get(res_id, []):
        if start_t < oe_t and end_t > os_t:
            return False
    return True


def _solve_model(
    mission: dict[str, Any],
    previous: dict[str, Any] | list[dict[str, Any]] | None = None,
    strategy: str = "full",
    weight: int = 100,
    affected_tasks: set[str] | None = None,
    frozen_tasks: set[str] | None = None,
    frozen_until: float = 0.0,
    strict_frozen: bool = False,
    allow_horizon_overrun: bool = False,
    time_limit_seconds: float = DEFAULT_TIME_LIMIT_SECONDS,
) -> dict[str, Any]:
    """Build and solve the OR-Tools CP-SAT scheduling/rescheduling model."""
    t0 = time.perf_counter()
    tasks = mission.get("tasks", [])
    resources = mission.get("resources", [])
    horizon_h = float(mission.get("horizon_hours", 12))
    weight = max(0, min(100, int(weight)))
    prev_by = _baseline_map(previous)
    affected = set(affected_tasks or ())
    explicit_frozen = set(frozen_tasks or ())

    # Collect all time values to choose an exact integer scale
    time_vals: list[float] = [horizon_h, frozen_until]
    for t in tasks:
        time_vals.extend([
            float(t.get("duration", 0.0)),
            float(t.get("deadline", horizon_h)),
            float(t.get("earliest_start", 0.0)),
        ])
        if "latest_end" in t:
            time_vals.append(float(t["latest_end"]))
    for r in resources:
        for s, e in _collect_resource_outages(r, horizon_h):
            time_vals.extend([s, e])
    for prev in prev_by.values():
        time_vals.append(float(prev.get("start", 0.0)))

    scale = _choose_scale(time_vals)
    horizon_t = _to_ticks(horizon_h, scale)
    frozen_until_t = _to_ticks(frozen_until, scale)

    # Determine effective upper horizon (only extended if a delayed task allows overrun)
    max_end_per_task: dict[str, int] = {}
    global_max_end_t = horizon_t
    for t in tasks:
        tid = t["id"]
        dur_t = _to_ticks(t["duration"], scale)
        es_t = _to_ticks(t.get("earliest_start", 0.0), scale)
        if "latest_end" in t:
            t_max = min(horizon_t, _to_ticks(t["latest_end"], scale)) if not t.get("allow_overrun") else _to_ticks(t["latest_end"], scale)
        elif allow_horizon_overrun or t.get("allow_overrun"):
            t_max = max(horizon_t, es_t + dur_t)
        else:
            t_max = horizon_t
        max_end_per_task[tid] = t_max
        global_max_end_t = max(global_max_end_t, t_max)

    # Merge outage intervals in ticks for each resource
    outages_ticks: dict[str, list[tuple[int, int]]] = {}
    for r in resources:
        rid = r["id"]
        raw = [(_to_ticks(s, scale), _to_ticks(e, scale)) for s, e in _collect_resource_outages(r, horizon_h)]
        outages_ticks[rid] = _merge_intervals(raw)

    # Determine which tasks are frozen (hard-pinned to their previous slot)
    pinned_tasks: dict[str, tuple[str, int]] = {}
    unfrozen_conflicts: list[str] = []
    for t in tasks:
        tid = t["id"]
        if tid not in prev_by:
            continue
        prev = prev_by[tid]
        prev_res = prev["resource"]
        prev_start_t = _to_ticks(prev["start"], scale)
        dur_t = _to_ticks(t["duration"], scale)
        earliest_t = _to_ticks(t.get("earliest_start", 0.0), scale)

        is_frozen = (
            bool(t.get("frozen", False))
            or tid in explicit_frozen
            or (frozen_until > 1e-9 and prev_start_t < frozen_until_t)
        )
        if strategy == "affected_only" and tid not in affected:
            is_frozen = True

        if not is_frozen:
            continue

        valid = (
            prev_res in {r["id"] for r in resources}
            and prev_res in _eligible_resources(t, resources)
            and _is_slot_valid(prev_res, prev_start_t, prev_start_t + dur_t, outages_ticks, max_end_per_task[tid], earliest_t)
        )
        if valid or strict_frozen:
            pinned_tasks[tid] = (prev_res, prev_start_t)
        else:
            unfrozen_conflicts.append(tid)

    # Build CP-SAT model
    model = cp_model.CpModel()
    resource_intervals: dict[str, list[cp_model.IntervalVar]] = {r["id"]: [] for r in resources}

    # Add fixed intervals for every resource outage
    for rid, merged in outages_ticks.items():
        for idx, (os_t, oe_t) in enumerate(merged):
            if oe_t > os_t:
                resource_intervals[rid].append(
                    model.new_fixed_size_interval_var(os_t, oe_t - os_t, f"outage_{rid}_{idx}")
                )

    scheduled_var: dict[str, cp_model.IntVar] = {}
    start_var: dict[str, cp_model.IntVar] = {}
    end_var: dict[str, cp_model.IntVar] = {}
    assign_var: dict[tuple[str, str], cp_model.IntVar] = {}
    dur_ticks_map: dict[str, int] = {}

    for t in tasks:
        tid = t["id"]
        dur_t = _to_ticks(t["duration"], scale)
        dur_ticks_map[tid] = dur_t
        earliest_t = _to_ticks(t.get("earliest_start", 0.0), scale)
        t_max_end = max_end_per_task[tid]
        latest_start_t = t_max_end - dur_t

        eligible = _eligible_resources(t, resources)
        if strategy == "right_shift" and tid in prev_by:
            prev_res = prev_by[tid]["resource"]
            eligible = [prev_res] if prev_res in eligible else []
            earliest_t = max(earliest_t, _to_ticks(prev_by[tid]["start"], scale))

        if tid in pinned_tasks:
            pin_res, pin_start = pinned_tasks[tid]
            is_sched = model.new_constant(1)
            s_v = model.new_constant(pin_start)
            e_v = model.new_constant(pin_start + dur_t)
            scheduled_var[tid] = is_sched
            start_var[tid] = s_v
            end_var[tid] = e_v
            for r in resources:
                rid = r["id"]
                if rid == pin_res:
                    a_v = model.new_constant(1)
                    assign_var[(tid, rid)] = a_v
                    iv = model.new_fixed_size_interval_var(pin_start, dur_t, f"iv_{tid}_{rid}")
                    resource_intervals[rid].append(iv)
                else:
                    assign_var[(tid, rid)] = model.new_constant(0)
            continue

        if latest_start_t < earliest_t or not eligible:
            # Task cannot possibly fit on any resource inside allowed bounds
            scheduled_var[tid] = model.new_constant(0)
            start_var[tid] = model.new_constant(0)
            end_var[tid] = model.new_constant(0)
            for r in resources:
                assign_var[(tid, r["id"])] = model.new_constant(0)
            continue

        is_sched = model.new_bool_var(f"sched_{tid}")
        s_v = model.new_int_var(0, max(0, latest_start_t), f"start_{tid}")
        e_v = model.new_int_var(0, max(0, t_max_end), f"end_{tid}")
        scheduled_var[tid] = is_sched
        start_var[tid] = s_v
        end_var[tid] = e_v

        model.add(s_v >= earliest_t).only_enforce_if(is_sched)
        model.add(e_v == s_v + dur_t).only_enforce_if(is_sched)
        model.add(e_v <= t_max_end).only_enforce_if(is_sched)
        # Canonical values when unscheduled to keep search space tight
        model.add(s_v == 0).only_enforce_if(~is_sched)
        model.add(e_v == 0).only_enforce_if(~is_sched)

        res_bools: list[cp_model.IntVar] = []
        for r in resources:
            rid = r["id"]
            if rid not in eligible:
                assign_var[(tid, rid)] = model.new_constant(0)
                continue
            a_v = model.new_bool_var(f"assign_{tid}_{rid}")
            assign_var[(tid, rid)] = a_v
            res_bools.append(a_v)
            iv = model.new_optional_interval_var(s_v, dur_t, e_v, a_v, f"iv_{tid}_{rid}")
            resource_intervals[rid].append(iv)

        model.add(sum(res_bools) == is_sched)

    # No-overlap constraint on every resource (includes outages and pinned tasks)
    for rid, ivs in resource_intervals.items():
        if ivs:
            model.add_no_overlap(ivs)

    # Task precedence constraints
    for t in tasks:
        tid = t["id"]
        preds = t.get("predecessors") or t.get("depends_on") or []
        for pid in preds:
            if pid not in scheduled_var:
                continue
            # If successor is scheduled, predecessor must also be scheduled and finish before start
            model.add_implication(scheduled_var[tid], scheduled_var[pid])
            model.add(start_var[tid] >= end_var[pid]).only_enforce_if(
                [scheduled_var[tid], scheduled_var[pid]]
            )

    # Right-shift order preservation on the same resource
    if strategy == "right_shift":
        by_res: dict[str, list[tuple[float, str]]] = {}
        for t in tasks:
            tid = t["id"]
            if tid in prev_by:
                by_res.setdefault(prev_by[tid]["resource"], []).append((float(prev_by[tid]["start"]), tid))
        for rid, items in by_res.items():
            items.sort()
            for (_, t1), (_, t2) in zip(items, items[1:]):
                model.add(start_var[t2] >= end_var[t1]).only_enforce_if(
                    [scheduled_var[t1], scheduled_var[t2]]
                )

    # ---- Objective function ----
    # All terms are integer-scaled so trade-offs between delay and stability are clean and predictable.
    obj_terms: list[cp_model.LinearExpr] = []

    # Base penalty weights (tuned so scale is invariant to TIME_SCALE)
    unit_hour = scale  # ticks per hour
    drop_base = 100_000 * unit_hour       # always prioritize keeping tasks scheduled
    tardiness_base = 600                  # per tick-priority (600*scale per hour-priority)
    missed_base = 250 * unit_hour         # per missed deadline * priority
    overrun_base = 2_000                  # per tick past nominal horizon_hours

    # Stability weights scale smoothly with slider weight in [0, 100]
    use_stability = strategy == "stable" and weight > 0
    if strategy == "stable":
        # Prioritize keeping tasks unchanged (fewest moved tasks / reassignments),
        # with shift magnitude as a gentler secondary term so one large shift on a
        # disrupted task never triggers cascading moves across unaffected crews.
        move_start_base = int(round(50 * weight * unit_hour))   # up to 5,000 * unit_hour per moved task
        move_res_base = int(round(30 * weight * unit_hour))     # extra penalty for switching resource
        shift_base = int(round(2 * weight))                     # gentler linear shift penalty per tick
    elif strategy == "right_shift":
        move_start_base = 0
        move_res_base = 0
        shift_base = 400
    elif strategy == "affected_only":
        move_start_base = 0
        move_res_base = 0
        shift_base = 100
    else:  # full
        move_start_base = 0
        move_res_base = 0
        shift_base = 0

    for t_idx, t in enumerate(tasks):
        tid = t["id"]
        priority = max(1, int(round(float(t.get("priority", 1)))))
        deadline_t = _to_ticks(t.get("deadline", horizon_h), scale)
        is_sched = scheduled_var[tid]
        s_v = start_var[tid]
        e_v = end_var[tid]

        # 1. Dropping penalty (weighted heavily by priority)
        obj_terms.append(drop_base * priority * (1 - is_sched))

        # 2. Delay / tardiness and missed deadline penalties
        tardy = model.new_int_var(0, max(0, max_end_per_task[tid] - deadline_t), f"tardy_{tid}")
        model.add(tardy >= e_v - deadline_t).only_enforce_if(is_sched)
        model.add(tardy == 0).only_enforce_if(~is_sched)
        obj_terms.append(tardiness_base * priority * tardy)

        if max_end_per_task[tid] > deadline_t:
            is_missed = model.new_bool_var(f"missed_{tid}")
            model.add(e_v > deadline_t).only_enforce_if([is_sched, is_missed])
            model.add(e_v <= deadline_t).only_enforce_if([is_sched, ~is_missed])
            model.add(is_missed == 0).only_enforce_if(~is_sched)
            obj_terms.append(missed_base * priority * is_missed)

        # 3. Soft horizon overrun penalty (only active if task allows overrun)
        if max_end_per_task[tid] > horizon_t:
            over = model.new_int_var(0, max_end_per_task[tid] - horizon_t, f"over_{tid}")
            model.add(over >= e_v - horizon_t).only_enforce_if(is_sched)
            model.add(over == 0).only_enforce_if(~is_sched)
            obj_terms.append(overrun_base * over)

        # 4. Stability penalties relative to previous schedule
        if tid in prev_by and tid not in pinned_tasks:
            prev = prev_by[tid]
            prev_res = prev["resource"]
            prev_start_t = _to_ticks(prev["start"], scale)
            # Tasks starting sooner get a stronger stability preference (up to 2.0x at t=0)
            proximity_pct = 100 + int(round(100 * max(0.0, horizon_h - float(prev["start"])) / max(horizon_h, 1.0)))

            if use_stability:
                # Extra penalty if a previously scheduled task is changed in start time
                if move_start_base > 0:
                    start_changed = model.new_bool_var(f"schg_{tid}")
                    model.add(s_v != prev_start_t).only_enforce_if([is_sched, start_changed])
                    model.add(s_v == prev_start_t).only_enforce_if([is_sched, ~start_changed])
                    model.add(start_changed == 0).only_enforce_if(~is_sched)
                    penalty = (move_start_base * proximity_pct) // 100
                    obj_terms.append(penalty * start_changed)

                # Extra penalty if task switches resource
                if move_res_base > 0 and (tid, prev_res) in assign_var:
                    same_res = assign_var[(tid, prev_res)]
                    res_changed = model.new_bool_var(f"rchg_{tid}")
                    model.add(res_changed == 1 - same_res).only_enforce_if(is_sched)
                    model.add(res_changed == 0).only_enforce_if(~is_sched)
                    penalty = (move_res_base * proximity_pct) // 100
                    obj_terms.append(penalty * res_changed)

                # Linear time shift magnitude penalty
                if shift_base > 0:
                    abs_shift = model.new_int_var(0, global_max_end_t, f"shift_{tid}")
                    model.add(abs_shift >= s_v - prev_start_t).only_enforce_if(is_sched)
                    model.add(abs_shift >= prev_start_t - s_v).only_enforce_if(is_sched)
                    model.add(abs_shift == 0).only_enforce_if(~is_sched)
                    penalty = (shift_base * proximity_pct) // 100
                    obj_terms.append(penalty * abs_shift)
            elif shift_base > 0:
                abs_shift = model.new_int_var(0, global_max_end_t, f"shift_{tid}")
                model.add(abs_shift >= s_v - prev_start_t).only_enforce_if(is_sched)
                model.add(abs_shift >= prev_start_t - s_v).only_enforce_if(is_sched)
                model.add(abs_shift == 0).only_enforce_if(~is_sched)
                obj_terms.append(shift_base * abs_shift)

        # 5. Small tie-breaker for packing (skipped on pure full/baseline where optimality
        #    is proven instantly at objective 0; packing runs in a quick phase-2 pass).
        if use_stability or shift_base > 0:
            obj_terms.append(1 * s_v)

    primary_obj = sum(obj_terms)
    model.minimize(primary_obj)

    # Warm-start hint for stable rescheduling: keep unconflicted tasks in their previous slots
    # so CP-SAT immediately explores high-stability solutions near the baseline.
    if use_stability:
        for t in tasks:
            tid = t["id"]
            if tid in pinned_tasks or tid not in prev_by:
                continue
            prev = prev_by[tid]
            prev_res = prev["resource"]
            prev_start_t = _to_ticks(prev["start"], scale)
            dur_t = dur_ticks_map[tid]
            earliest_t = _to_ticks(t.get("earliest_start", 0.0), scale)
            if _is_slot_valid(prev_res, prev_start_t, prev_start_t + dur_t, outages_ticks, max_end_per_task[tid], earliest_t):
                model.add_hint(scheduled_var[tid], 1)
                model.add_hint(start_var[tid], prev_start_t)
                if (tid, prev_res) in assign_var:
                    model.add_hint(assign_var[(tid, prev_res)], 1)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_seconds)
    solver.parameters.num_search_workers = NUM_SEARCH_WORKERS
    solver.parameters.random_seed = 42

    status = solver.solve(model)
    status_name = solver.status_name(status)

    # For baseline / full re-plans, run a quick second pass fixing the optimal primary cost
    # to pack tasks cleanly from t=0 and assign consistently across resources.
    if (
        status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        and not use_stability
        and shift_base == 0
    ):
        opt_primary = int(round(solver.objective_value))
        pack_terms: list[cp_model.LinearExpr] = []
        for t in tasks:
            tid = t["id"]
            if tid in pinned_tasks:
                continue
            pack_terms.append(2 * start_var[tid])
            for r_idx, r in enumerate(resources):
                if r_idx > 0:
                    pack_terms.append(r_idx * assign_var[(tid, r["id"])])
        if pack_terms:
            model.add(primary_obj <= opt_primary)
            model.minimize(sum(pack_terms))
            pack_solver = cp_model.CpSolver()
            pack_solver.parameters.max_time_in_seconds = min(0.15, float(time_limit_seconds))
            pack_solver.parameters.num_search_workers = NUM_SEARCH_WORKERS
            pack_solver.parameters.random_seed = 42
            # Hint with the phase-1 solution so phase 2 never fails to find a feasible point
            for t in tasks:
                tid = t["id"]
                if tid in pinned_tasks:
                    continue
                model.add_hint(scheduled_var[tid], solver.value(scheduled_var[tid]))
                model.add_hint(start_var[tid], solver.value(start_var[tid]))
            pack_status = pack_solver.solve(model)
            if pack_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                solver = pack_solver
                # Preserve the phase-1 status (OPTIMAL if phase 1 proved optimal quality)
                if status_name != "OPTIMAL":
                    status_name = pack_solver.status_name(pack_status)
                status = cp_model.OPTIMAL if status_name == "OPTIMAL" else pack_status
            obj_out = opt_primary
        else:
            obj_out = opt_primary
    else:
        obj_out = round(solver.objective_value, 2) if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None

    solve_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    assignments: list[dict[str, Any]] = []
    dropped: list[str] = []

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        for t in tasks:
            tid = t["id"]
            if solver.value(scheduled_var[tid]) == 1:
                assigned_res = None
                for r in resources:
                    if solver.value(assign_var[(tid, r["id"])]) == 1:
                        assigned_res = r["id"]
                        break
                st = solver.value(start_var[tid])
                en = solver.value(end_var[tid])
                assignments.append({
                    "task": tid,
                    "resource": assigned_res,
                    "start": _from_ticks(st, scale),
                    "end": _from_ticks(en, scale),
                })
            else:
                dropped.append(tid)
        # Keep deterministic ordering matching baseline style: by resource then start
        res_order = {r["id"]: idx for idx, r in enumerate(resources)}
        assignments.sort(key=lambda a: (res_order.get(a["resource"], 999), a["start"], a["task"]))
    else:
        dropped = [t["id"] for t in tasks]

    return {
        "solver": "ortools-cp-sat",
        "status": status_name,
        "assignments": assignments,
        "dropped": dropped,
        "metrics": {
            "strategy": strategy,
            "weight": weight,
            "scale": scale,
            "solve_time_ms": solve_ms,
            "objective_value": obj_out,
            "pinned_tasks": sorted(pinned_tasks.keys()),
            "unfrozen_conflicts": unfrozen_conflicts,
            "scheduled_count": len(assignments),
            "dropped_count": len(dropped),
        },
    }


def solve_baseline(
    mission: dict[str, Any],
    time_limit_seconds: float = DEFAULT_TIME_LIMIT_SECONDS,
) -> dict[str, Any]:
    """Generate an initial optimal schedule for a mission from scratch using CP-SAT."""
    return _solve_model(
        mission=mission,
        previous=None,
        strategy="full",
        weight=0,
        time_limit_seconds=time_limit_seconds,
    )


def solve_reschedule(
    mission: dict[str, Any],
    previous_schedule: dict[str, Any] | list[dict[str, Any]],
    scenario: dict[str, Any] | list[dict[str, Any]],
    strategy: str = "stable",
    weight: int = 100,
    frozen_tasks: set[str] | None = None,
    frozen_until: float = 0.0,
    strict_frozen: bool = False,
    time_limit_seconds: float = DEFAULT_TIME_LIMIT_SECONDS,
) -> dict[str, Any]:
    """Apply a disruption scenario and generate a rescheduled plan using CP-SAT."""
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy {strategy!r}; expected one of {STRATEGIES}")

    if isinstance(scenario, list):
        disruptions: list[dict[str, Any]] = []
        for s in scenario:
            if "kind" in s:
                disruptions.append(s)
            else:
                disruptions.extend(normalize_scenario(mission, s))
    else:
        disruptions = normalize_scenario(mission, scenario)

    disrupted_mission, affected, added_tasks = apply_disruptions(
        mission, disruptions, previous=previous_schedule
    )

    result = _solve_model(
        mission=disrupted_mission,
        previous=previous_schedule,
        strategy=strategy,
        weight=weight,
        affected_tasks=affected,
        frozen_tasks=frozen_tasks,
        frozen_until=frozen_until,
        strict_frozen=strict_frozen,
        time_limit_seconds=time_limit_seconds,
    )
    result["disruption"] = disruptions
    result["added_tasks"] = added_tasks
    result["metrics"]["affected_tasks"] = sorted(affected)
    return result


def validate_schedule(
    mission: dict[str, Any],
    schedule: dict[str, Any],
    disruptions: list[dict[str, Any]] | None = None,
    frozen_tasks: set[str] | None = None,
    previous: dict[str, Any] | None = None,
) -> list[str]:
    """Validate a schedule against hard scheduling constraints. Returns list of violation messages."""
    violations: list[str] = []
    if disruptions:
        mission, _, _ = apply_disruptions(mission, disruptions, previous=previous)

    tasks_by = {t["id"]: t for t in mission.get("tasks", [])}
    resources_by = {r["id"]: r for r in mission.get("resources", [])}
    horizon = float(mission.get("horizon_hours", 12))
    assignments = schedule.get("assignments", [])
    by_task: dict[str, dict[str, Any]] = {}
    by_res: dict[str, list[dict[str, Any]]] = {rid: [] for rid in resources_by}

    for a in assignments:
        tid = a["task"]
        rid = a["resource"]
        start = float(a["start"])
        end = float(a["end"])
        if tid in by_task:
            violations.append(f"Task {tid} is assigned more than once")
        by_task[tid] = a
        if tid not in tasks_by:
            violations.append(f"Unknown task {tid}")
            continue
        t = tasks_by[tid]
        if rid not in resources_by:
            violations.append(f"Task {tid} assigned to unknown resource {rid}")
            continue
        expected_dur = float(t["duration"])
        if abs((end - start) - expected_dur) > 1e-6:
            violations.append(f"Task {tid} duration mismatch: {end - start} != {expected_dur}")
        if start < float(t.get("earliest_start", 0.0)) - 1e-6:
            violations.append(f"Task {tid} starts before earliest_start ({start} < {t['earliest_start']})")
        if not t.get("allow_overrun") and end > horizon + 1e-6:
            violations.append(f"Task {tid} exceeds horizon ({end} > {horizon})")
        for os_t, oe_t in _collect_resource_outages(resources_by[rid], horizon):
            if _intervals_overlap(start, end, os_t, oe_t):
                violations.append(f"Task {tid} on {rid} overlaps outage [{os_t}, {oe_t})")
        by_res[rid].append(a)

    for rid, items in by_res.items():
        items.sort(key=lambda x: (x["start"], x["end"]))
        for a, b in zip(items, items[1:]):
            if float(b["start"]) < float(a["end"]) - 1e-6:
                violations.append(f"Overlap on {rid}: {a['task']} ({a['start']}-{a['end']}) and {b['task']} ({b['start']}-{b['end']})")

    for tid, a in by_task.items():
        t = tasks_by.get(tid)
        if not t:
            continue
        for pid in t.get("predecessors") or t.get("depends_on") or []:
            if pid not in by_task:
                violations.append(f"Task {tid} scheduled without predecessor {pid}")
            elif float(a["start"]) < float(by_task[pid]["end"]) - 1e-6:
                violations.append(f"Precedence violated: {tid} starts at {a['start']} before {pid} ends at {by_task[pid]['end']}")

    if frozen_tasks and previous:
        prev_by = _baseline_map(previous)
        for tid in frozen_tasks:
            if tid in prev_by and tid in by_task:
                p, c = prev_by[tid], by_task[tid]
                if c["resource"] != p["resource"] or abs(float(c["start"]) - float(p["start"])) > 1e-6:
                    violations.append(f"Frozen task {tid} moved from {p['resource']}@{p['start']} to {c['resource']}@{c['start']}")

    return violations
