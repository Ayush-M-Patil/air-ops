"""Pure weather logic: read a forecast, judge the risk, apply a demo storm. No Django, easy to test."""
import math

HOURS = 12                      # how many hours ahead the page looks
LEVELS = ("low", "medium", "high")

SIMULATIONS = {
    "none": "Live conditions",
    "storm_bravo": "Simulate: thunderstorm over Base Bravo",
    "fog_alpha": "Simulate: dense fog over Base Alpha",
}
# base id, hours affected, the weather those hours are replaced with
_SIM_RULES = {
    "storm_bravo": ("Bravo", range(4, 10), {"code": 95, "gust": 70.0, "wind": 45.0, "rain": 12.0, "vis": 2500.0}),
    "fog_alpha": ("Alpha", range(2, 7), {"code": 45, "gust": 12.0, "wind": 6.0, "rain": 0.0, "vis": 600.0}),
}


def _at(block, name, i):
    values = block.get(name)
    return values[i] if values and i < len(values) else None


def parse_open_meteo(payload, now):
    """Open-Meteo answers with one object, or a list of objects for several places. Returns rows per place."""
    places = payload if isinstance(payload, list) else [payload]
    key = now.strftime("%Y-%m-%dT%H:00")
    out = []
    for place in places:
        block = place["hourly"]
        times = block["time"]
        start = times.index(key) if key in times else 0
        rows = []
        for i in range(start, min(start + HOURS, len(times))):
            rows.append({"time": times[i][11:16], "temp": _at(block, "temperature_2m", i),
                         "rain": _at(block, "precipitation", i), "code": _at(block, "weather_code", i),
                         "vis": _at(block, "visibility", i), "wind": _at(block, "wind_speed_10m", i),
                         "gust": _at(block, "wind_gusts_10m", i)})
        out.append(rows)
    return out


def sample_forecast(bases, now):
    """Calm, believable weather used when the live service cannot be reached."""
    out = {}
    for n, b in enumerate(bases):
        rows = []
        for h in range(HOURS):
            hour = (now.hour + h) % 24
            rows.append({"time": f"{hour:02d}:00", "temp": round(26 + 3 * math.sin((hour - 9) / 24 * 2 * math.pi) + n, 1),
                         "rain": 0.0, "code": 2, "vis": 10000.0, "wind": 12.0 + n, "gust": 20.0 + 2 * n})
        out[b["id"]] = rows
    return out


def risk_of(h):
    """Judge one hour at one base. Returns (level, reasons)."""
    reasons, score = [], 0

    def raise_to(level, why):
        nonlocal score
        score = max(score, level)
        reasons.append(why)

    code = h.get("code") or 0
    gust = h.get("gust") or 0
    vis = h["vis"] if h.get("vis") is not None else 10000
    rain = h.get("rain") or 0

    if code >= 95:
        raise_to(2, "thunderstorm")
    if gust >= 60:
        raise_to(2, f"gusts {round(gust)} km/h")
    elif gust >= 40:
        raise_to(1, f"gusts {round(gust)} km/h")
    if vis < 1000:
        raise_to(2, f"visibility {round(vis)} m")
    elif vis < 5000:
        raise_to(1, f"visibility {round(vis)} m")
    if rain >= 10:
        raise_to(2, f"heavy rain {rain} mm/h")
    elif rain >= 4:
        raise_to(1, f"rain {rain} mm/h")
    return LEVELS[score], reasons


def annotate(forecast):
    """Adds level and reasons to every hour."""
    for rows in forecast.values():
        for h in rows:
            h["level"], h["reasons"] = risk_of(h)
    return forecast


def apply_simulation(forecast, sim):
    """Replaces some hours with stormy or foggy weather, for demonstrations."""
    rule = _SIM_RULES.get(sim)
    if not rule or rule[0] not in forecast:
        return forecast
    base_id, hours, change = rule
    for i in hours:
        if i < len(forecast[base_id]):
            forecast[base_id][i].update(change)
    return forecast


def worst(rows):
    return LEVELS[max(LEVELS.index(h["level"]) for h in rows)] if rows else "low"


def tasks_at_risk(mission, schedule, forecast):
    """Planned flights to a base whose weather turns medium or high while the flight is planned."""
    tasks = {t["id"]: t for t in mission["tasks"]}
    out = []
    for a in sorted(schedule["assignments"], key=lambda x: x["start"]):
        t = tasks[a["task"]]
        rows = forecast.get(t.get("base"))
        if not rows:
            continue
        first, last = int(math.floor(a["start"])), int(math.ceil(a["end"])) - 1
        bad = [(h, rows[h]) for h in range(max(first, 0), min(last, len(rows) - 1) + 1) if rows[h]["level"] != "low"]
        if not bad:
            continue
        level = LEVELS[max(LEVELS.index(r["level"]) for _, r in bad)]
        why = []
        for _, r in bad:
            for reason in r["reasons"]:
                if reason not in why:
                    why.append(reason)
        out.append({"task": a["task"], "name": t["name"], "base": t["base"], "start": a["start"], "end": a["end"],
                    "level": level, "reasons": why, "hours": [rows[h]["time"] for h, _ in bad]})
    return out