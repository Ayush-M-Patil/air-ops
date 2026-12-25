"""Checks a mission data file (data/missions/*.json) BEFORE the app or the solver uses it.

Why: a typo in a JSON file (a wrong resource id, a deadline earlier than the task
duration...) would otherwise show up later as a confusing crash or a wrong schedule.

How to use:
    errors, warnings = validate_mission(mission_dict)
    - errors   -> the file must be fixed (the data is wrong)
    - warnings -> the file works, but something is risky or vague

Pure Python (no Django), so it is easy to test and easy to explain.
"""
import re

CLASSIFICATIONS = ("RESTRICTED", "CONFIDENTIAL", "SECRET")
RESOURCE_STATUSES = ("AVAILABLE", "IN_MISSION", "MAINTENANCE", "OUTAGE")
MISSION_STATUSES = ("Planned", "Active", "Completed", "On hold")
MISSION_PRIORITIES = ("Low", "Medium", "High")
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")  # the mission id is used inside URLs
EPS = 1e-6


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _dupes(ids):
    seen, out = set(), set()
    for i in ids:
        if i in seen:
            out.add(i)
        seen.add(i)
    return sorted(out)


def validate_mission(m):
    """Return (errors, warnings) for one mission dictionary."""
    errors, warnings = [], []
    err, warn = errors.append, warnings.append

    if not isinstance(m, dict):
        return ["The mission file must contain one JSON object."], []

    # 1. Required top-level fields
    for key in ("id", "name", "status", "priority", "classification", "horizon_hours",
                "description", "resources", "tasks", "scenarios"):
        if key not in m:
            err(f"Missing field '{key}'.")
    if errors:
        return errors, warnings  # the checks below need these fields

    if not isinstance(m["id"], str) or not ID_PATTERN.match(m["id"]):
        err(f"Mission id {m['id']!r} must be lowercase letters, digits, '-' or '_' (it is used in URLs).")
    if m["status"] not in MISSION_STATUSES:
        err(f"Mission status {m['status']!r} must be one of {MISSION_STATUSES}.")
    if m["priority"] not in MISSION_PRIORITIES:
        err(f"Mission priority {m['priority']!r} must be one of {MISSION_PRIORITIES}.")
    if str(m["classification"]).upper() not in CLASSIFICATIONS:
        err(f"Classification {m['classification']!r} must be one of {CLASSIFICATIONS}.")
    horizon = m["horizon_hours"]
    if not _is_num(horizon) or horizon <= 0:
        err("horizon_hours must be a number greater than 0.")
        return errors, warnings

    # 2. Bases
    bases = m.get("bases", [])
    base_ids = {b.get("id") for b in bases}
    for d in _dupes([b.get("id") for b in bases]):
        err(f"Duplicate base id {d!r}.")
    for b in bases:
        if not (_is_num(b.get("lat")) and -90 <= b["lat"] <= 90 and _is_num(b.get("lon")) and -180 <= b["lon"] <= 180):
            err(f"Base {b.get('id')!r} needs lat between -90 and 90 and lon between -180 and 180.")

    # 3. Resources
    resources = m["resources"]
    if not resources:
        err("The mission has no resources.")
    for d in _dupes([r.get("id") for r in resources]):
        err(f"Duplicate resource id {d!r}.")
    for r in resources:
        rid = r.get("id")
        if not rid or not r.get("name") or not r.get("type"):
            err(f"Resource {rid!r} needs id, name and type.")
        if r.get("status") not in RESOURCE_STATUSES:
            err(f"Resource {rid}: status {r.get('status')!r} must be one of {RESOURCE_STATUSES}.")
        for field in ("health", "fuel"):
            v = r.get(field)
            if not _is_num(v) or not 0 <= v <= 100:
                err(f"Resource {rid}: {field} must be a number from 0 to 100 (got {v!r}).")
    resource_ids = {r.get("id") for r in resources}
    resource_types = {str(r.get("type", "")).upper() for r in resources}
    working_types = {str(r.get("type", "")).upper() for r in resources if r.get("status") == "AVAILABLE"}

    # 4. Tasks
    tasks = m["tasks"]
    if not tasks:
        err("The mission has no tasks.")
    for d in _dupes([t.get("id") for t in tasks]):
        err(f"Duplicate task id {d!r}.")
    task_ids = {t.get("id") for t in tasks}
    for t in tasks:
        tid = t.get("id")
        if not tid or not t.get("name"):
            err(f"Task {tid!r} needs id and name.")
        dur, dl = t.get("duration"), t.get("deadline")
        if not _is_num(dur) or dur <= 0:
            err(f"Task {tid}: duration must be a number greater than 0 (got {dur!r}).")
            continue
        if not _is_num(dl):
            err(f"Task {tid}: deadline must be a number.")
            continue
        es = t.get("earliest_start", 0)
        if not _is_num(es) or es < 0:
            err(f"Task {tid}: earliest_start must be 0 or more.")
            es = 0
        if es + dur > dl + EPS:
            err(f"Task {tid}: earliest start {es} + duration {dur} is later than its deadline {dl}, so it can never be on time.")
        if dl > horizon + EPS:
            warn(f"Task {tid}: deadline {dl} is after the mission horizon {horizon}.")
        if not isinstance(t.get("priority"), int) or not 1 <= t["priority"] <= 5:
            err(f"Task {tid}: priority must be a whole number from 1 to 5.")
        if "base" in t and t["base"] not in base_ids:
            err(f"Task {tid}: base {t['base']!r} does not exist in 'bases'.")
        if "resource_type" in t:
            need = str(t["resource_type"]).upper()
            if need not in resource_types:
                err(f"Task {tid}: no resource has type {t['resource_type']!r}.")
            elif need not in working_types:
                warn(f"Task {tid}: every {t['resource_type']} resource is unavailable.")
        if "required_resource" in t and t["required_resource"] not in resource_ids:
            err(f"Task {tid}: required_resource {t['required_resource']!r} does not exist.")
        for p in t.get("predecessors", []):
            if p not in task_ids:
                err(f"Task {tid}: predecessor {p!r} does not exist.")
            elif p == tid:
                err(f"Task {tid} cannot be its own predecessor.")
    _check_cycles(tasks, err)

    # 5. Workload: is the plan even possible?
    available = [r for r in resources if r.get("status") == "AVAILABLE"]
    total_work = sum(t["duration"] for t in tasks if _is_num(t.get("duration")))
    capacity = len(available) * horizon
    if capacity and total_work > capacity:
        err(f"Total task time {total_work}h is more than the capacity {capacity}h of the available resources.")
    elif capacity and total_work > 0.85 * capacity:
        warn(f"Workload is {round(100 * total_work / capacity)}% of capacity; there is little room to recover from a disruption.")

    # 6. Premade baseline (optional)
    _check_baseline(m, tasks, resource_ids, horizon, err)

    # 7. Scenarios
    _check_scenarios(m, task_ids, resource_ids, horizon, err, warn)
    return errors, warnings


def _check_cycles(tasks, err):
    after = {t.get("id"): list(t.get("predecessors", [])) for t in tasks}
    state = {}  # id -> 1 (in progress) or 2 (done)

    def visit(tid, path):
        if state.get(tid) == 2 or tid not in after:
            return
        if state.get(tid) == 1:
            err("Predecessors form a loop: " + " -> ".join(path + [tid]))
            return
        state[tid] = 1
        for p in after[tid]:
            visit(p, path + [tid])
        state[tid] = 2

    for tid in after:
        visit(tid, [])


def _check_baseline(m, tasks, resource_ids, horizon, err):
    by_task = {t.get("id"): t for t in tasks}
    per_resource = {}
    seen = set()
    for a in m.get("baseline", []):
        tid, rid, start = a.get("task"), a.get("resource"), a.get("start")
        if tid not in by_task:
            err(f"Baseline: unknown task {tid!r}.")
            continue
        if rid not in resource_ids:
            err(f"Baseline: task {tid} uses unknown resource {rid!r}.")
            continue
        if not _is_num(start) or start < 0:
            err(f"Baseline: task {tid} needs a start time of 0 or more.")
            continue
        if tid in seen:
            err(f"Baseline: task {tid} appears twice.")
        seen.add(tid)
        end = start + by_task[tid]["duration"]
        if end > horizon + EPS:
            err(f"Baseline: task {tid} ends at {end}, after the horizon {horizon}.")
        per_resource.setdefault(rid, []).append((start, end, tid))
    for rid, items in per_resource.items():
        items.sort()
        for (s1, e1, t1), (s2, e2, t2) in zip(items, items[1:]):
            if s2 < e1 - EPS:
                err(f"Baseline: {t1} and {t2} overlap on {rid}.")


def _check_scenarios(m, task_ids, resource_ids, horizon, err, warn):
    scenarios = m["scenarios"]
    for d in _dupes([s.get("id") for s in scenarios]):
        err(f"Duplicate scenario id {d!r}.")
    for s in scenarios:
        sid, kind = s.get("id"), str(s.get("type", "")).lower()
        if not sid or not s.get("title"):
            err(f"Scenario {sid!r} needs id and title.")
        if "breakdown" in kind:
            if "resource" not in s or "from" not in s or "to" not in s:
                warn(f"Scenario {sid}: a breakdown should say resource, from and to; otherwise the solver has to guess.")
                continue
            if s["resource"] not in resource_ids:
                err(f"Scenario {sid}: resource {s['resource']!r} does not exist.")
            if not (_is_num(s["from"]) and _is_num(s["to"]) and 0 <= s["from"] < s["to"] <= horizon):
                err(f"Scenario {sid}: need 0 <= from < to <= {horizon}.")
        elif "delay" in kind:
            if "task" not in s or "delay" not in s:
                warn(f"Scenario {sid}: a delay should say task and delay; otherwise the solver has to guess.")
                continue
            if s["task"] not in task_ids:
                err(f"Scenario {sid}: task {s['task']!r} does not exist.")
            if not _is_num(s["delay"]) or s["delay"] <= 0:
                err(f"Scenario {sid}: delay must be greater than 0.")
        elif "urgent" in kind or "new" in kind:
            u = s.get("urgent_task")
            if u is None:
                warn(f"Scenario {sid}: no 'urgent_task' given; the solver will invent a default one.")
            elif not (_is_num(u.get("duration")) and u["duration"] > 0 and _is_num(u.get("deadline"))):
                err(f"Scenario {sid}: urgent_task needs a duration greater than 0 and a deadline.")
            elif u.get("id") in task_ids:
                err(f"Scenario {sid}: urgent task id {u['id']!r} already exists in 'tasks'.")
        elif "early" in kind or "return" in kind:
            if s.get("resource") not in resource_ids:
                err(f"Scenario {sid}: resource {s.get('resource')!r} does not exist.")
            elif not (_is_num(s.get("available_until")) and 0 < s["available_until"] < horizon):
                err(f"Scenario {sid}: available_until must be between 0 and {horizon}.")
        else:
            err(f"Scenario {sid}: unknown type {s.get('type')!r}.")
