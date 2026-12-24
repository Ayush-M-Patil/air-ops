"""Pure calculations for the analytics page. No Django imports, so they are easy to test."""

CATEGORIES = [
    ("signins", "Sign-ins"),
    ("failed", "Failed or locked"),
    ("denied", "Access denied"),
    ("plans", "Plans and disruptions"),
    ("other", "Other"),
]


def utilisation(mission, schedule):
    """How busy each aircraft or vehicle is over the planning window, in percent."""
    horizon = mission["horizon_hours"]
    busy = {r["id"]: 0.0 for r in mission["resources"]}
    for a in schedule["assignments"]:
        busy[a["resource"]] += a["end"] - a["start"]
    return [{"resource": r["id"], "name": r["name"], "busy": round(busy[r["id"]], 2),
             "percent": round(100 * busy[r["id"]] / horizon, 1)} for r in mission["resources"]]


def human_duration(seconds):
    s = int(round(seconds))
    if s < 60:
        return f"{s} s"
    minutes, s = divmod(s, 60)
    if minutes < 60:
        return f"{minutes} min" + (f" {s} s" if s else "")
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min"


def decision_stats(decided_rows):
    """decided_rows: (state, submitted_at, decided_at) for plans that were approved or rejected."""
    approved = sum(1 for s, _, _ in decided_rows if s == "approved")
    rejected = sum(1 for s, _, _ in decided_rows if s == "rejected")
    total = approved + rejected
    seconds = [(d - s).total_seconds() for _, s, d in decided_rows if d and s]
    return {
        "approved": approved, "rejected": rejected,
        "approval_rate": round(100 * approved / total) if total else None,
        "avg_seconds": sum(seconds) / len(seconds) if seconds else None,
    }


def category(action):
    if action == "login":
        return "signins"
    if action in ("login_failed", "login_locked"):
        return "failed"
    if action in ("access_denied", "login_denied"):
        return "denied"
    if action.startswith("plan_") or action in ("inject_disruption", "view_plan", "view_comparison"):
        return "plans"
    return "other"


def pivot_activity(rows, days):
    """rows: dicts {day, action, n}. Returns one series per category with a count for each day."""
    index = {d: i for i, d in enumerate(days)}
    series = {key: [0] * len(days) for key, _ in CATEGORIES}
    for r in rows:
        i = index.get(r["day"])
        if i is not None:
            series[category(r["action"])][i] += r["n"]
    return {"days": [d.strftime("%d %b") for d in days],
            "series": [{"key": k, "label": label, "values": series[k]} for k, label in CATEGORIES]}


def moved_count(before, after):
    """How many tasks differ between two schedules (moved, or no longer scheduled)."""
    after_by = {a["task"]: a for a in after["assignments"]}
    n = 0
    for b in before["assignments"]:
        a = after_by.get(b["task"])
        if a is None or a["resource"] != b["resource"] or abs(a["start"] - b["start"]) > 1e-9:
            n += 1
    return n


def csv_safe(value):
    """Stops spreadsheet programs from running a cell as a formula (CSV injection)."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text