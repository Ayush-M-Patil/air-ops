"""Pure logic for the simulation clock: which tasks are blocked, the event log, and the model the page plays."""

ORDER = {"fault": 0, "weather": 1, "blocked": 2, "start": 3, "done": 4, "ok": 5}


def blocked_tasks(schedule, outage):
    """Tasks planned on an aircraft at a time when that aircraft is down."""
    if not outage:
        return set()
    return {a["task"] for a in schedule["assignments"]
            if a["resource"] == outage["resource"] and a["start"] < outage["to"] and a["end"] > outage["from"]}


def build_events(mission, schedule, bases, outage, blocked):
    """Everything that happens during the day, in time order."""
    names = {t["id"]: t["name"] for t in mission["tasks"]}
    events = []
    if outage:
        events.append({"t": outage["from"], "kind": "fault", "text": f"{outage['resource']} goes down (breakdown)"})
        events.append({"t": outage["to"], "kind": "ok", "text": f"{outage['resource']} is serviceable again"})
    for a in schedule["assignments"]:
        if a["task"] in blocked:
            events.append({"t": a["start"], "kind": "blocked",
                           "text": f"{a['task']} cannot fly: {a['resource']} is down ({names[a['task']]})"})
        else:
            events.append({"t": a["start"], "kind": "start", "text": f"{a['task']} starts on {a['resource']}: {names[a['task']]}"})
            events.append({"t": a["end"], "kind": "done", "text": f"{a['task']} completed on {a['resource']}"})
    for b in bases:
        prev = "low"
        for i, row in enumerate(b["hours"]):
            if row["level"] != prev:
                if row["level"] == "low":
                    text = f"{b['name']}: weather clears"
                else:
                    why = ", ".join(row["reasons"]) or "poor conditions"
                    text = f"{b['name']}: weather turns {row['level'].upper()} ({why})"
                events.append({"t": i, "kind": "weather", "text": text})
                prev = row["level"]
    events.sort(key=lambda e: (e["t"], ORDER[e["kind"]]))
    return events


def build_model(mission, schedule, forecast, outage):
    """Everything the browser needs to play the day. forecast: base id -> hourly rows with level and reasons."""
    tasks = {t["id"]: t for t in mission["tasks"]}
    blocked = blocked_tasks(schedule, outage)
    bases = [{"id": b["id"], "name": b["name"],
              "hours": [{"time": r["time"], "level": r["level"], "reasons": r["reasons"]} for r in forecast.get(b["id"], [])]}
             for b in mission.get("bases", [])]
    return {
        "horizon": mission["horizon_hours"],
        "resources": [{"id": r["id"], "name": r["name"]} for r in mission["resources"]],
        "outage": outage,
        "tasks": sorted(({"task": a["task"], "name": tasks[a["task"]]["name"], "resource": a["resource"],
                          "start": a["start"], "end": a["end"], "base": tasks[a["task"]].get("base"),
                          "blocked": a["task"] in blocked} for a in schedule["assignments"]),
                        key=lambda k: (k["start"], k["task"])),
        "bases": bases,
        "events": build_events(mission, schedule, bases, outage, blocked),
        "dropped": list(schedule.get("dropped", [])),
    }