"""Pure helpers for the approval pages. No Django imports, so they are easy to test."""


def outage_of(scenario):
    """The outage block to draw, if the scenario is a breakdown."""
    if scenario and scenario.get("type") == "Resource breakdown" and "resource" in scenario:
        return {"resource": scenario["resource"], "from": scenario["from"], "to": scenario["to"]}
    return None


def chart_payload(mission, before, after, diff, outage):
    """Everything diffgantt.js needs to draw the before and after charts."""
    names = {t["id"]: t["name"] for t in mission["tasks"]}
    before_by = {a["task"]: a for a in before["assignments"]}

    def listing(schedule):
        return [{"task": a["task"], "name": names[a["task"]], "resource": a["resource"],
                 "start": a["start"], "end": a["end"]} for a in schedule["assignments"]]

    return {
        "horizon": mission["horizon_hours"], "resources": [r["id"] for r in mission["resources"]],
        "outage": outage, "before": listing(before), "after": listing(after),
        "changed": [c["task"] for c in diff["changed"]],
        "dropped": [{"task": t, "name": names[t], "resource": before_by[t]["resource"],
                     "start": before_by[t]["start"], "end": before_by[t]["end"]}
                    for t in after.get("dropped", []) if t in before_by],
    }


def soldier_tasks(mission, previous, current, resource):
    """What one crew (one aircraft or vehicle) sees: their tasks, which changed, and what was taken away."""
    names = {t["id"]: t["name"] for t in mission["tasks"]}
    prev_by = {a["task"]: a for a in previous["assignments"]} if previous else {}
    cur_by = {a["task"]: a for a in current["assignments"]}

    mine = []
    for a in sorted((x for x in current["assignments"] if x["resource"] == resource), key=lambda x: x["start"]):
        p = prev_by.get(a["task"])
        changed = p is not None and (p["resource"] != a["resource"] or abs(p["start"] - a["start"]) > 1e-9)
        mine.append({"task": a["task"], "name": names[a["task"]], "start": a["start"], "end": a["end"],
                     "changed": changed, "was": f"{p['resource']} at {p['start']} h" if changed else ""})

    removed = []
    for p in sorted(prev_by.values(), key=lambda x: x["start"]):
        if p["resource"] != resource:
            continue
        c = cur_by.get(p["task"])
        if c is None:
            where = "dropped from the plan"
        elif c["resource"] != resource:
            where = f"moved to {c['resource']} at {c['start']} h"
        else:
            continue
        removed.append({"task": p["task"], "name": names[p["task"]], "was": f"{p['start']} to {p['end']} h", "where": where})
    return mine, removed