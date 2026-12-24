import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from .plan_logic import outage_of
from .simulation_logic import blocked_tasks, build_events, build_model
from .weather_logic import annotate, apply_simulation, sample_forecast

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    with open(ROOT / path, encoding="utf-8") as f:
        return json.load(f)


MISSION = load("data/missions/relief_airlift.json")
TASKS = {t["id"]: t for t in MISSION["tasks"]}
ORIGINAL = {"assignments": [{"task": a["task"], "resource": a["resource"], "start": a["start"],
                             "end": a["start"] + TASKS[a["task"]]["duration"]} for a in MISSION["baseline"]], "dropped": []}
STABLE = load("data/samples/relief-airlift/s1_stable.json")
RIGHT_SHIFT = load("data/samples/relief-airlift/s1_right_shift.json")
OUTAGE = outage_of(MISSION["scenarios"][0])
NOW = datetime(2026, 12, 8, 14, 0, tzinfo=timezone.utc)


def forecast(sim="none"):
    return annotate(apply_simulation(sample_forecast(MISSION["bases"], NOW), sim))


class BlockedTests(unittest.TestCase):
    def test_original_plan_collides_with_the_breakdown(self):
        self.assertEqual(blocked_tasks(ORIGINAL, OUTAGE), {"M5", "M6"})

    def test_the_approved_stable_plan_avoids_it(self):
        self.assertEqual(blocked_tasks(STABLE, OUTAGE), set())

    def test_a_task_starting_exactly_when_the_aircraft_returns_is_fine(self):
        self.assertEqual(blocked_tasks(RIGHT_SHIFT, OUTAGE), set())

    def test_no_breakdown_no_blocks(self):
        self.assertEqual(blocked_tasks(ORIGINAL, None), set())


class EventTests(unittest.TestCase):
    def model(self, schedule, sim="none", outage=OUTAGE):
        return build_model(MISSION, schedule, forecast(sim), outage)

    def test_breakdown_story_in_time_order(self):
        events = self.model(ORIGINAL)["events"]
        times = [e["t"] for e in events]
        self.assertEqual(times, sorted(times))
        texts = [e["text"] for e in events]
        self.assertTrue(any("R2 goes down" in t for t in texts))
        self.assertTrue(any(t.startswith("M5 cannot fly") for t in texts))
        self.assertTrue(any("R2 is serviceable" in t for t in texts))
        self.assertFalse(any(t.startswith("M5 starts") or t.startswith("M5 completed") for t in texts))

    def test_storm_over_bravo_starts_at_hour_4_and_clears_at_hour_10(self):
        weather = [e for e in self.model(STABLE, "storm_bravo", None)["events"] if e["kind"] == "weather"]
        self.assertEqual([(e["t"], "HIGH" in e["text"] or "clears" in e["text"]) for e in weather], [(4, True), (10, True)])
        self.assertIn("Base Bravo", weather[0]["text"])

    def test_every_planned_task_starts_and_finishes(self):
        events = self.model(STABLE, outage=None)["events"]
        self.assertEqual(sum(e["kind"] == "start" for e in events), len(STABLE["assignments"]))
        self.assertEqual(sum(e["kind"] == "done" for e in events), len(STABLE["assignments"]))


class ModelTests(unittest.TestCase):
    def test_shape(self):
        m = build_model(MISSION, RIGHT_SHIFT, forecast(), None)
        self.assertEqual((m["horizon"], len(m["resources"]), len(m["bases"])), (12, 4, 3))
        self.assertEqual(m["dropped"], ["M6"])
        self.assertEqual([k["start"] for k in m["tasks"]], sorted(k["start"] for k in m["tasks"]))
        self.assertTrue(all(len(b["hours"]) == 12 for b in m["bases"]))


if __name__ == "__main__":
    unittest.main()