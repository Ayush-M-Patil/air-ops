import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from .weather_logic import (HOURS, annotate, apply_simulation, parse_open_meteo, risk_of, sample_forecast,
                            tasks_at_risk, worst)

ROOT = Path(__file__).resolve().parent.parent
with open(ROOT / "data/missions/relief_airlift.json", encoding="utf-8") as f:
    MISSION = json.load(f)
TASKS = {t["id"]: t for t in MISSION["tasks"]}
BEFORE = {"assignments": [{"task": a["task"], "resource": a["resource"], "start": a["start"],
                           "end": a["start"] + TASKS[a["task"]]["duration"]} for a in MISSION["baseline"]], "dropped": []}
NOW = datetime(2026, 12, 8, 14, 20, tzinfo=timezone.utc)


def fake_open_meteo(places=2):
    """The same shape Open-Meteo returns: a list of places, each with two days of hourly numbers."""
    times = [f"2026-12-{8 + d:02d}T{h:02d}:00" for d in range(2) for h in range(24)]
    one = {"hourly": {"time": times, "temperature_2m": [25.0] * 48, "precipitation": [0.0] * 48,
                      "weather_code": [1] * 48, "visibility": [10000.0] * 48,
                      "wind_speed_10m": [10.0] * 48, "wind_gusts_10m": [20.0] * 48}}
    return [json.loads(json.dumps(one)) for _ in range(places)]


class ParseTests(unittest.TestCase):
    def test_starts_at_the_current_hour_and_gives_twelve_hours(self):
        out = parse_open_meteo(fake_open_meteo(3), NOW)
        self.assertEqual(len(out), 3)
        self.assertEqual(len(out[0]), HOURS)
        self.assertEqual((out[0][0]["time"], out[0][-1]["time"]), ("14:00", "01:00"))

    def test_single_place_reply_is_accepted(self):
        out = parse_open_meteo(fake_open_meteo(1)[0], NOW)
        self.assertEqual(len(out), 1)

    def test_missing_values_do_not_crash(self):
        payload = fake_open_meteo(1)
        del payload[0]["hourly"]["visibility"]
        row = parse_open_meteo(payload, NOW)[0][0]
        self.assertIsNone(row["vis"])
        self.assertEqual(risk_of(row)[0], "low")


class RiskTests(unittest.TestCase):
    def test_levels(self):
        calm = {"code": 2, "gust": 20, "vis": 10000, "rain": 0}
        self.assertEqual(risk_of(calm), ("low", []))
        self.assertEqual(risk_of({**calm, "gust": 45})[0], "medium")
        self.assertEqual(risk_of({**calm, "gust": 65})[0], "high")
        self.assertEqual(risk_of({**calm, "vis": 800})[0], "high")
        self.assertEqual(risk_of({**calm, "code": 95})[0], "high")
        level, reasons = risk_of({**calm, "rain": 5, "vis": 3000})
        self.assertEqual(level, "medium")
        self.assertEqual(len(reasons), 2)

    def test_sample_weather_is_calm(self):
        bases = MISSION["bases"]
        f = annotate(sample_forecast(bases, NOW))
        self.assertEqual({worst(rows) for rows in f.values()}, {"low"})
        self.assertEqual(len(f["Alpha"]), HOURS)


class SimulationAndImpactTests(unittest.TestCase):
    def forecast(self, sim):
        return annotate(apply_simulation(sample_forecast(MISSION["bases"], NOW), sim))

    def test_storm_over_bravo_hits_bravo_flights_only(self):
        f = self.forecast("storm_bravo")
        self.assertEqual((worst(f["Alpha"]), worst(f["Bravo"]), worst(f["Charlie"])), ("low", "high", "low"))
        hits = tasks_at_risk(MISSION, BEFORE, f)
        self.assertEqual([t["task"] for t in hits], ["M5", "M6"])
        self.assertTrue(all(t["level"] == "high" and t["base"] == "Bravo" for t in hits))

    def test_fog_over_alpha_hits_alpha_flights(self):
        hits = tasks_at_risk(MISSION, BEFORE, self.forecast("fog_alpha"))
        self.assertEqual([t["task"] for t in hits], ["M1", "M2"])

    def test_no_simulation_no_impact(self):
        self.assertEqual(tasks_at_risk(MISSION, BEFORE, self.forecast("none")), [])

    def test_unknown_simulation_changes_nothing(self):
        self.assertEqual(worst(self.forecast("bogus")["Bravo"]), "low")


if __name__ == "__main__":
    unittest.main()