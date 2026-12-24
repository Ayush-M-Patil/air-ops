import json
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .analytics_logic import (csv_safe, decision_stats, human_duration, moved_count, pivot_activity,
                              utilisation)

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    with open(ROOT / path, encoding="utf-8") as f:
        return json.load(f)


MISSION = load("data/missions/relief_airlift.json")
TASKS = {t["id"]: t for t in MISSION["tasks"]}
BEFORE = {"assignments": [{"task": a["task"], "resource": a["resource"], "start": a["start"],
                           "end": a["start"] + TASKS[a["task"]]["duration"]} for a in MISSION["baseline"]], "dropped": []}


class UtilisationTests(unittest.TestCase):
    def test_baseline_utilisation_per_aircraft(self):
        got = {u["resource"]: u["percent"] for u in utilisation(MISSION, BEFORE)}
        self.assertEqual(got, {"R1": 70.8, "R2": 66.7, "R3": 66.7, "R4": 50.0})


class DecisionTests(unittest.TestCase):
    def test_rates_and_average_time(self):
        t = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
        rows = [("approved", t, t + timedelta(minutes=2)), ("approved", t, t + timedelta(minutes=4)),
                ("rejected", t, t + timedelta(minutes=6))]
        s = decision_stats(rows)
        self.assertEqual((s["approved"], s["rejected"], s["approval_rate"]), (2, 1, 67))
        self.assertEqual(s["avg_seconds"], 240)

    def test_no_decisions_yet(self):
        s = decision_stats([])
        self.assertIsNone(s["approval_rate"])
        self.assertIsNone(s["avg_seconds"])

    def test_human_duration(self):
        self.assertEqual([human_duration(x) for x in (5, 90, 120, 3600 + 300)], ["5 s", "1 min 30 s", "2 min", "1 h 5 min"])


class ActivityTests(unittest.TestCase):
    def test_pivot_counts_by_category_and_day(self):
        days = [date(2026, 12, 7), date(2026, 12, 8)]
        rows = [{"day": date(2026, 12, 8), "action": "login", "n": 3},
                {"day": date(2026, 12, 8), "action": "login_failed", "n": 2},
                {"day": date(2026, 12, 8), "action": "login_locked", "n": 1},
                {"day": date(2026, 12, 7), "action": "plan_approved", "n": 1},
                {"day": date(2026, 12, 1), "action": "login", "n": 9}]          # outside the window: ignored
        out = pivot_activity(rows, days)
        series = {s["key"]: s["values"] for s in out["series"]}
        self.assertEqual(series["signins"], [0, 3])
        self.assertEqual(series["failed"], [0, 3])
        self.assertEqual(series["plans"], [1, 0])
        self.assertEqual(out["days"], ["07 Dec", "08 Dec"])


class SafetyTests(unittest.TestCase):
    def test_csv_formulas_are_neutralised(self):
        self.assertEqual(csv_safe("=1+1"), "'=1+1")
        self.assertEqual(csv_safe("@cmd"), "'@cmd")
        self.assertEqual(csv_safe("normal text"), "normal text")
        self.assertEqual(csv_safe(None), "")


class MovedTests(unittest.TestCase):
    def test_counts_moves_and_drops(self):
        stable = load("data/samples/relief-airlift/s1_stable.json")
        shifted = load("data/samples/relief-airlift/s1_right_shift.json")
        full = load("data/samples/relief-airlift/s1_full.json")
        self.assertEqual([moved_count(BEFORE, s) for s in (stable, shifted, full)], [2, 2, 8])


if __name__ == "__main__":
    unittest.main()