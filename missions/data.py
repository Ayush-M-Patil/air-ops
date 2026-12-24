"""Reads the premade mission files in /data/missions. Database models come in a later stage."""
import json

from django.conf import settings

from accounts.roles import LEVEL_NUMBER


def _load_all():
    missions = {}
    for path in sorted(settings.AIROPS_DATA_DIR.glob("*.json")):
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        missions[m["id"]] = m
    return missions


def classification_of(m):
    """RESTRICTED / CONFIDENTIAL / SECRET. A missing or unknown label counts as SECRET (fail closed)."""
    name = str(m.get("classification", "SECRET")).upper()
    return name if name in LEVEL_NUMBER else "SECRET"


def level_of(m):
    return LEVEL_NUMBER[classification_of(m)]


def list_missions():
    """Short version of every mission, for the mission-select cards."""
    return [
        {
            "id": m["id"], "name": m["name"], "status": m["status"], "priority": m["priority"],
            "description": m["description"], "task_count": len(m["tasks"]),
            "resource_count": len(m["resources"]), "window": m["horizon_hours"],
            "classification": classification_of(m), "level": level_of(m),
        }
        for m in _load_all().values()
    ]


def get_mission(mission_id):
    return _load_all().get(mission_id)


def gantt_rows(m):
    """One row per scheduled task: which resource, when it starts, how long it runs."""
    tasks = {t["id"]: t for t in m["tasks"]}
    return [
        {
            "task": a["task"], "name": tasks[a["task"]]["name"], "resource": a["resource"],
            "start": a["start"], "duration": tasks[a["task"]]["duration"],
            "deadline": tasks[a["task"]]["deadline"],
        }
        for a in m["baseline"]
    ]


def summarise(m):
    """The numbers shown on the KPI cards."""
    tasks = {t["id"]: t for t in m["tasks"]}
    busy = {r["id"]: 0.0 for r in m["resources"]}
    late = 0
    for a in m["baseline"]:
        t = tasks[a["task"]]
        busy[a["resource"]] += t["duration"]
        if a["start"] + t["duration"] > t["deadline"]:
            late += 1
    horizon = m["horizon_hours"]
    return {
        "tasks_total": len(m["tasks"]),
        "tasks_scheduled": len(m["baseline"]),
        "resources_total": len(m["resources"]),
        "resources_available": sum(1 for r in m["resources"] if r["status"] == "AVAILABLE"),
        "utilisation": round(100 * sum(busy.values()) / (horizon * len(m["resources"]))),
        "late": late,
    }