import json
import unittest
from pathlib import Path

from .plan_logic import chart_payload, outage_of, soldier_tasks

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    with open(ROOT / path, encoding="utf-8") as f:
        return json.load(f)


MISSION = load("data/missions/relief_airlift.json")
TASKS = {t["id"]: t for t in MISSION["tasks"]}
BEFORE = {"assignments": [{"task": a["task"], "resource": a["resource"], "start": a["start"],
                           "end": a["start"] + TASKS[a["task"]]["duration"]} for a in MISSION["baseline"]], "dropped": []}


def sample(name):
    return load(f"data/samples/relief-airlift/s1_{name}.json")


class SoldierViewTests(unittest.TestCase):
    def test_no_plan_means_nothing_flagged(self):
        mine, removed = soldier_tasks(MISSION, None, BEFORE, "R2")
        self.assertEqual([t["task"] for t in mine], ["M4", "M5", "M6"])
        self.assertFalse(any(t["changed"] for t in mine))
        self.assertEqual(removed, [])

    def test_stable_plan_for_the_crew_of_r2(self):
        mine, removed = soldier_tasks(MISSION, BEFORE, sample("stable"), "R2")
        self.assertEqual([(t["task"], t["changed"]) for t in mine], [("M4", False), ("M6", True)])
        self.assertEqual(mine[1]["was"], "R2 at 6.5 h")
        self.assertEqual([(r["task"], r["where"]) for r in removed], [("M5", "moved to R4 at 7 h")])

    def test_dropped_task_is_reported_to_the_crew(self):
        mine, removed = soldier_tasks(MISSION, BEFORE, sample("right_shift"), "R2")
        self.assertEqual([r["where"] for r in removed], ["dropped from the plan"])
        self.assertTrue(any(t["task"] == "M5" and t["changed"] for t in mine))

    def test_other_crew_unaffected(self):
        mine, removed = soldier_tasks(MISSION, BEFORE, sample("stable"), "R1")
        self.assertFalse(any(t["changed"] for t in mine))
        self.assertEqual(removed, [])


class PayloadTests(unittest.TestCase):
    def test_outage_only_for_breakdowns(self):
        self.assertEqual(outage_of(MISSION["scenarios"][0]), {"resource": "R2", "from": 2, "to": 7})
        self.assertIsNone(outage_of(MISSION["scenarios"][1]))

    def test_dropped_task_is_drawn_where_it_used_to_be(self):
        diff = {"changed": [{"task": "M5"}, {"task": "M6"}]}
        p = chart_payload(MISSION, BEFORE, sample("right_shift"), diff, None)
        self.assertEqual([d["task"] for d in p["dropped"]], ["M6"])
        self.assertEqual(p["dropped"][0]["resource"], "R2")


if __name__ == "__main__":
    unittest.main()