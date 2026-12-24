"""Weather page. The server asks the free Open-Meteo service (cached for 10 minutes), the browser never does."""
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from django.core.cache import cache
from django.shortcuts import render

from accounts.audit import log
from accounts.decorators import role_required

from . import data, services, weather_logic as wl

API = "https://api.open-meteo.com/v1/forecast"
HOURLY = "temperature_2m,precipitation,weather_code,visibility,wind_speed_10m,wind_gusts_10m"
CACHE_SECONDS = 600


def fetch_open_meteo(bases, timeout=5):
    query = urllib.parse.urlencode({
        "latitude": ",".join(str(b["lat"]) for b in bases), "longitude": ",".join(str(b["lon"]) for b in bases),
        "hourly": HOURLY, "forecast_days": 2, "timezone": "UTC"})
    req = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": "AirOps-college-project"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def get_forecast(bases, now=None):
    """Returns (forecast by base id, source). Source is "live" or "sample"."""
    now = now or datetime.now(timezone.utc)
    key = "wx:" + ";".join(f"{b['lat']},{b['lon']}" for b in bases) + now.strftime(":%Y%m%d%H")
    rows = cache.get(key)
    if rows is None:
        try:
            rows = wl.parse_open_meteo(fetch_open_meteo(bases), now)
            cache.set(key, rows, CACHE_SECONDS)
        except Exception:                                   # no internet, service down, unexpected reply...
            return wl.sample_forecast(bases, now), "sample"
    return {b["id"]: [dict(r) for r in rows[i]] for i, b in enumerate(bases)}, "live"


@role_required("planner", "commander", "admin")
def weather(request):
    profile = request.user.profile
    allowed = [c for c in data.list_missions() if c["level"] <= profile.clearance]
    wanted = request.GET.get("mission") or request.session.get("mission_id")
    chosen = next((c for c in allowed if c["id"] == wanted), allowed[0] if allowed else None)
    m = data.get_mission(chosen["id"]) if chosen else None
    bases = (m or {}).get("bases", [])

    sim = request.GET.get("sim", "none")
    if sim not in wl.SIMULATIONS:
        sim = "none"

    cards, impacts, source, counts = [], [], "sample", {"high": 0, "medium": 0}
    if m and bases:
        forecast, source = get_forecast(bases)
        forecast = wl.apply_simulation(forecast, sim)       # demo storm or fog, if one was chosen
        wl.annotate(forecast)                               # adds a risk level to every hour
        for b in bases:
            rows = forecast[b["id"]]
            level = wl.worst(rows)
            if level in counts:
                counts[level] += 1
            reasons = []
            for h in rows:
                for r in h["reasons"]:
                    if r not in reasons:
                        reasons.append(r)
            cards.append({**b, "now": rows[0], "hours": rows, "level": level, "reasons": reasons})
        impacts = wl.tasks_at_risk(m, services.baseline_schedule(m), forecast)
        request.session["mission_id"] = m["id"]
        log(request, "view_weather", f"{m['name']}, source {source}, simulation {sim}")

    payload = {"bases": [{"id": c["id"], "name": c["name"], "lat": c["lat"], "lon": c["lon"], "level": c["level"],
                          "reasons": c["reasons"]} for c in cards]}
    return render(request, "missions/weather.html", {
        "allowed": allowed, "chosen": chosen, "mission": m, "classification": data.classification_of(m) if m else "",
        "cards": cards, "impacts": impacts, "source": source, "sim": sim, "sims": wl.SIMULATIONS,
        "sim_label": wl.SIMULATIONS[sim],
        "counts": counts, "payload": payload, "has_bases": bool(bases),
    })