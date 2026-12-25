"""An INDEPENDENT referee for schedules.

The solver (scheduler.py) builds schedules. This file only CHECKS them, using its own
simple rules and none of the solver's code. If the solver ever has a bug, this checker
is the second pair of eyes that catches it.

Hard rules (a violation means the schedule is wrong):
  1. every task is either scheduled once or listed as dropped; none vanish
  2. each scheduled task runs exactly its duration
  3. no task starts before time 0 or before its earliest start
  4. no task ends after the horizon (unless it was delayed past it on purpose)
  5. a task only runs on a resource of the right type
  6. nothing runs on a resource while it is broken, in maintenance, or already recalled
  7. one resource does one task at a time
  8. a task never starts before its predecessors have finished
  9. a delayed task does not start before (old start + delay)
Deadlines are SOFT in AirOps (the solver may finish late but is penalised), so they are
reported separately by late_tasks().
"""
EPS = 1e-6


def disruptions_from_scenario(scenario):
    """Read a scenario that states its numbers explicitly. Vague scenarios give no disruptions."""
    kind = str(scenario.get("type", "")).lower()
    out = []
    if "breakdown" in kind and {"resource", "from", "to"} <= scenario.keys():
        out.append({"kind": "breakdown", "resource": scenario["resource"],
                    "from": float(scenario["from"]), "to": float(scenario["to"])})
    elif "delay" in kind and {"task", "delay"} <= scenario.keys():
        out.append({"kind": "delay", "task": scenario["task"], "delay": float(scenario["delay"])})
    elif "early" in kind and {"resource", "available_until"} <= scenario.keys():
        out.append({"kind": "early_return", "resource": scenario["resource"],
                    "until": float(scenario["available_until"])})
    elif "urgent" in kind and scenario.get("urgent_task"):
        out.append({"kind": "urgent", "task": dict(scenario["urgent_task"])})
    return out


def _flatten(schedule):
    """Services return normal tasks in 'assignments' and urgent ones in 'urgent_tasks'. Merge them."""
    assigned = [dict(a) for a in schedule.get("assignments", [])]
    dropped = list(schedule.get("dropped", []))
    extra_tasks = {}
    for u in schedule.get("urgent_tasks", []):
        extra_tasks[u["task"]] = {"id": u["task"], "duration": u.get("duration"), "deadline": u.get("deadline"),
                                  "priority": u.get("priority")}
        if u.get("status") == "dropped" or u.get("start") is None:
            dropped.append(u["task"])
        else:
            assigned.append({"task": u["task"], "resource": u["resource"], "start": u["start"], "end": u["end"]})
    return assigned, dropped, extra_tasks


def check_schedule(mission, schedule, disruptions=(), previous=None):
    """Return a list of violation messages. An empty list means the schedule is valid."""
    problems = []
    assigned, dropped, extra_tasks = _flatten(schedule)
    horizon = float(mission["horizon_hours"])
    tasks = {t["id"]: t for t in mission["tasks"]}
    for d in disruptions:                       # urgent tasks given by the scenario itself
        if d["kind"] == "urgent":
            tasks.setdefault(d["task"]["id"], d["task"])
    for tid, t in extra_tasks.items():
        tasks.setdefault(tid, t)
    resources = {r["id"]: r for r in mission["resources"]}
    old_start = {a["task"]: float(a["start"]) for a in (previous or {}).get("assignments", [])}
    delays = {d["task"]: d["delay"] for d in disruptions if d["kind"] == "delay"}

    # Rule 1: nothing vanishes, nothing twice
    names = [a["task"] for a in assigned]
    for tid in sorted({n for n in names if names.count(n) > 1}):
        problems.append(f"Task {tid} is scheduled more than once.")
    for tid in tasks:
        if tid not in names and tid not in dropped:
            problems.append(f"Task {tid} is neither scheduled nor dropped.")
        if tid in names and tid in dropped:
            problems.append(f"Task {tid} is both scheduled and dropped.")
    for tid in names:
        if tid not in tasks:
            problems.append(f"Unknown task {tid} in the schedule.")

    # Where is each resource unavailable? (start, end, why)
    blocked = {rid: [] for rid in resources}
    for rid, r in resources.items():
        if r.get("status") != "AVAILABLE":
            blocked[rid].append((0.0, horizon, f"status {r.get('status')}"))
        for w in r.get("outages", []):
            blocked[rid].append((float(w["from"]), float(w["to"]), "outage"))
    for d in disruptions:
        if d["kind"] == "breakdown" and d["resource"] in blocked:
            blocked[d["resource"]].append((d["from"], d["to"], "breakdown"))
        if d["kind"] == "early_return" and d["resource"] in blocked:
            blocked[d["resource"]].append((d["until"], horizon, "recalled early"))

    by_task, by_resource = {}, {}
    for a in assigned:
        tid, rid = a["task"], a["resource"]
        t = tasks.get(tid)
        if t is None:
            continue
        s, e = float(a["start"]), float(a["end"])
        by_task[tid] = (s, e)
        if rid not in resources:
            problems.append(f"Task {tid} is on unknown resource {rid}.")
            continue
        by_resource.setdefault(rid, []).append((s, e, tid))
        if t.get("duration") is not None and abs((e - s) - float(t["duration"])) > EPS:    # rule 2
            problems.append(f"Task {tid}: runs {e - s}h but needs {t['duration']}h.")
        if s < -EPS or s < float(t.get("earliest_start", 0)) - EPS:                          # rule 3
            problems.append(f"Task {tid} starts too early ({s}).")
        if e > horizon + EPS and not (t.get("allow_overrun") or tid in delays):              # rule 4
            problems.append(f"Task {tid} ends at {e}, after the horizon {horizon}.")
        need = t.get("resource_type")                                                         # rule 5
        if need and str(resources[rid].get("type", "")).upper() != str(need).upper():
            problems.append(f"Task {tid} needs a {need} but is on {rid} ({resources[rid].get('type')}).")
        if t.get("required_resource") and t["required_resource"] != rid:
            problems.append(f"Task {tid} must run on {t['required_resource']}, not {rid}.")
        for bs, be, why in blocked[rid]:                                                      # rule 6
            if s < be - EPS and e > bs + EPS:
                problems.append(f"Task {tid} on {rid} overlaps {why} ({bs}-{be}).")
        if tid in delays and tid in old_start and s < old_start[tid] + delays[tid] - EPS:    # rule 9
            problems.append(f"Task {tid} was delayed by {delays[tid]}h but starts at {s}.")

    for rid, items in by_resource.items():                                                    # rule 7
        items.sort()
        for (s1, e1, t1), (s2, e2, t2) in zip(items, items[1:]):
            if s2 < e1 - EPS:
                problems.append(f"Overlap on {rid}: {t1} ({s1}-{e1}) and {t2} ({s2}-{e2}).")

    for tid, (s, _e) in by_task.items():                                                      # rule 8
        for p in tasks[tid].get("predecessors", []):
            if p not in by_task:
                problems.append(f"Task {tid} is scheduled but its predecessor {p} is not.")
            elif s < by_task[p][1] - EPS:
                problems.append(f"Task {tid} starts at {s} before predecessor {p} ends at {by_task[p][1]}.")
    return problems


def late_tasks(mission, schedule):
    """Soft rule: tasks that finish after their deadline. Returns [(task_id, hours_late)]."""
    assigned, _dropped, extra = _flatten(schedule)
    deadlines = {t["id"]: t.get("deadline") for t in mission["tasks"]}
    deadlines.update({k: v.get("deadline") for k, v in extra.items()})
    late = []
    for a in assigned:
        dl = deadlines.get(a["task"])
        if dl is not None and float(a["end"]) > float(dl) + EPS:
            late.append((a["task"], round(float(a["end"]) - float(dl), 2)))
    return late


def disruptions_from_result(result):
    """For scenarios that were vague in the data file: use what the solver says it applied.
    This only translates the format; the actual checking above stays independent."""
    out = []
    for d in result.get("disruption", []):
        k = d.get("kind")
        if k == "resource_breakdown":
            out.append({"kind": "breakdown", "resource": d["resource"], "from": float(d["from"]), "to": float(d["to"])})
        elif k == "early_return":
            out.append({"kind": "early_return", "resource": d["resource"], "until": float(d["available_until"])})
        elif k == "mission_delay" and "delay" in d:
            out.append({"kind": "delay", "task": d["task"], "delay": float(d["delay"])})
        elif k == "urgent_mission":
            out.append({"kind": "urgent", "task": dict(d["task_data"])})
    return out
