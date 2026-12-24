"""Focused unit and integration tests for Member 2's OR-Tools CP-SAT scheduler.

Pure unittest (no Django DB required) so it runs both via:
  python -m unittest missions.test_scheduler
and via Django's test runner:
  python manage.py test accounts missions
"""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from . import analytics_logic, plan_logic, scheduler, services, simulation_logic

ROOT = Path(__file__).resolve().parent.parent


def load_mission(name):
    with open(ROOT / "data" / "missions" / name, encoding="utf-8") as f:
        return json.load(f)


RELIEF = load_mission("relief_airlift.json")
PATROL = load_mission("patrol_rotation.json")
SUPPLY = load_mission("supply_convoy.json")


class BaselineSchedulingTests(unittest.TestCase):
    def test_baseline_optimal_valid_and_deterministic_for_all_missions(self):
        for m in (RELIEF, PATROL, SUPPLY):
            b1 = services.baseline_schedule(m)
            b2 = services.baseline_schedule(m)
            self.assertEqual(b1["solver"], "ortools-cp-sat")
            self.assertEqual(b1["status"], "OPTIMAL")
            self.assertEqual(b1["dropped"], [])
            self.assertEqual(len(b1["assignments"]), len(m["tasks"]))
            self.assertEqual(b1["assignments"], b2["assignments"])
            self.assertEqual(scheduler.validate_schedule(m, b1), [])

            kpis = services.delay_kpis(m, b1)
            self.assertEqual(kpis["total_delay"], 0.0)
            self.assertEqual(kpis["missed"], 0)
            self.assertEqual(kpis["dropped"], 0)
            self.assertEqual(kpis["scheduled"], len(m["tasks"]))

    def test_fractional_durations_and_exact_scale(self):
        mission = {
            "id": "frac-test",
            "horizon_hours": 10,
            "resources": [{"id": "R1", "name": "A1", "status": "AVAILABLE"}],
            "tasks": [
                {"id": "T1", "name": "Quarter hour", "duration": 1.25, "deadline": 3, "priority": 2},
                {"id": "T2", "name": "Half hour", "duration": 2.5, "deadline": 5, "priority": 2},
                {"id": "T3", "name": "Three quarter", "duration": 1.75, "deadline": 7, "priority": 1},
            ],
        }
        res = scheduler.solve_baseline(mission)
        self.assertEqual(res["status"], "OPTIMAL")
        self.assertEqual(res["dropped"], [])
        self.assertEqual(res["metrics"]["scale"], 4)
        self.assertEqual(scheduler.validate_schedule(mission, res), [])


class DisruptionReschedulingTests(unittest.TestCase):
    def test_resource_breakdown_respects_outage_across_strategies(self):
        before = services.baseline_schedule(RELIEF)
        scenario = services.get_scenario(RELIEF, "s1")
        disruptions = scheduler.normalize_scenario(RELIEF, scenario)
        for strategy in services.STRATEGIES:
            after = services.replan(RELIEF, "s1", strategy, weight=100)
            self.assertIsNotNone(after)
            self.assertIn(after["status"], ("OPTIMAL", "FEASIBLE"))
            violations = scheduler.validate_schedule(RELIEF, after, disruptions=disruptions, previous=before)
            self.assertEqual(violations, [], f"{strategy} violated constraints: {violations}")
            outage = plan_logic.outage_of(scenario)
            self.assertEqual(simulation_logic.blocked_tasks(after, outage), set())

    def test_mission_delay_respects_earliest_start_and_overrun(self):
        # M9 starts at 9.0 in RELIEF["baseline"], duration 2.0, deadline 12.0, horizon 12.0
        # Delaying by 1.5h pushes earliest_start to 10.5 and end to 12.5 (late, not dropped).
        prev = services._baseline_from_file(RELIEF)
        scenario = {"id": "s2", "title": "Evacuation flight delayed by weather", "type": "Mission delay", "task": "M9", "delay": 1.5}
        res = scheduler.solve_reschedule(RELIEF, prev, scenario, strategy="stable", weight=100)
        self.assertIn(res["status"], ("OPTIMAL", "FEASIBLE"))
        by_task = {a["task"]: a for a in res["assignments"]}
        self.assertIn("M9", by_task, "Delayed high-priority evacuation flight should run late rather than be dropped")
        self.assertGreaterEqual(by_task["M9"]["start"], 10.5 - 1e-6)
        self.assertGreaterEqual(by_task["M9"]["end"], 12.5 - 1e-6)
        disr = scheduler.normalize_scenario(RELIEF, scenario)
        self.assertEqual(scheduler.validate_schedule(RELIEF, res, disruptions=disr, previous=prev), [])
        kpis = services.delay_kpis(RELIEF, res)
        self.assertGreaterEqual(kpis["total_delay"], 0.5 - 1e-6)
        self.assertGreaterEqual(kpis["missed"], 1)

    def test_urgent_mission_addition_raw_and_service_contract(self):
        before = services.baseline_schedule(RELIEF)
        scenario = services.get_scenario(RELIEF, "s3")

        # Raw solver schedules U1 directly inside assignments without overlaps
        raw = scheduler.solve_reschedule(RELIEF, before, scenario, strategy="full", weight=0)
        self.assertIn("U1", {a["task"] for a in raw["assignments"]})
        disr = scheduler.normalize_scenario(RELIEF, scenario)
        self.assertEqual(scheduler.validate_schedule(RELIEF, raw, disruptions=disr, previous=before), [])

        # services.replan separates unknown task ID U1 into urgent_tasks for UI safety
        ui_sched = services.replan(RELIEF, "s3", "stable", weight=100)
        known_ids = {t["id"] for t in RELIEF["tasks"]}
        self.assertTrue(all(a["task"] in known_ids for a in ui_sched["assignments"]))
        self.assertTrue(all(t in known_ids for t in ui_sched["dropped"]))
        self.assertEqual(len(ui_sched["urgent_tasks"]), 1)
        u = ui_sched["urgent_tasks"][0]
        self.assertEqual(u["task"], "U1")
        self.assertEqual(u["status"], "scheduled")

        # Urgent flight delay is still accurately accounted for in delay_kpis
        kpis = services.delay_kpis(RELIEF, ui_sched)
        expected_u_late = max(0.0, u["end"] - u["deadline"])
        self.assertGreaterEqual(kpis["total_delay"], expected_u_late - 1e-6)

    def test_early_return_and_unavailable_resource(self):
        mission = {
            "id": "early-ret",
            "horizon_hours": 10,
            "resources": [
                {"id": "R1", "name": "A1", "status": "AVAILABLE"},
                {"id": "R2", "name": "A2", "status": "AVAILABLE"},
                {"id": "R3", "name": "Down", "status": "UNAVAILABLE"},
            ],
            "tasks": [
                {"id": "T1", "name": "Task 1", "duration": 3, "deadline": 4, "priority": 2},
                {"id": "T2", "name": "Task 2", "duration": 3, "deadline": 8, "priority": 2},
                {"id": "T3", "name": "Task 3", "duration": 2, "deadline": 9, "priority": 1},
            ],
        }
        base = scheduler.solve_baseline(mission)
        self.assertTrue(all(a["resource"] != "R3" for a in base["assignments"]))

        prev_res = base["assignments"][0]["resource"]
        scenario = {"id": "er1", "title": "Early return", "type": "Early return", "resource": prev_res, "available_until": 5}
        res = scheduler.solve_reschedule(mission, base, scenario, strategy="stable", weight=100)
        for a in res["assignments"]:
            self.assertNotEqual(a["resource"], "R3")
            if a["resource"] == prev_res:
                self.assertLessEqual(a["end"], 5 + 1e-6)
        disr = scheduler.normalize_scenario(mission, scenario)
        self.assertEqual(scheduler.validate_schedule(mission, res, disruptions=disr, previous=base), [])


class StabilityAndConstraintsTests(unittest.TestCase):
    def test_tradeoff_monotonicity_on_relief_s1(self):
        before = services.baseline_schedule(RELIEF)
        rows = services.tradeoff(RELIEF, "s1", before)
        self.assertEqual([r["weight"] for r in rows], list(services.WEIGHT_STOPS))
        moves = [r["moved"] for r in rows]
        # Higher stability weight should move no more tasks than lower weight
        self.assertLessEqual(moves[-1], moves[0])
        self.assertEqual(moves, sorted(moves, reverse=True))
        for r in rows:
            self.assertEqual(r["dropped"], 0)

    def test_frozen_tasks_are_preserved(self):
        before = services.baseline_schedule(RELIEF)
        # Pick two tasks NOT on R2 (unaffected by s1 outage on R2 2-7)
        frozen_candidates = [a["task"] for a in before["assignments"] if a["resource"] != "R2"][:2]
        self.assertEqual(len(frozen_candidates), 2)
        scenario = services.get_scenario(RELIEF, "s1")
        res = scheduler.solve_reschedule(
            RELIEF, before, scenario, strategy="full", weight=0, frozen_tasks=set(frozen_candidates)
        )
        self.assertEqual(
            scheduler.validate_schedule(RELIEF, res, frozen_tasks=set(frozen_candidates), previous=before),
            [],
        )
        before_by = {a["task"]: a for a in before["assignments"]}
        after_by = {a["task"]: a for a in res["assignments"]}
        for tid in frozen_candidates:
            self.assertEqual(after_by[tid]["resource"], before_by[tid]["resource"])
            self.assertEqual(after_by[tid]["start"], before_by[tid]["start"])

    def test_frozen_until_window_preserves_early_tasks(self):
        before = services.baseline_schedule(RELIEF)
        scenario = {"id": "d1", "type": "Mission delay", "task": "M9", "delay": 1.0}
        res = scheduler.solve_reschedule(RELIEF, before, scenario, strategy="full", weight=0, frozen_until=3.0)
        early_non_delayed = {a["task"] for a in before["assignments"] if a["start"] < 3.0 and a["task"] != "M9"}
        self.assertTrue(early_non_delayed)
        before_by = {a["task"]: a for a in before["assignments"]}
        after_by = {a["task"]: a for a in res["assignments"]}
        for tid in early_non_delayed:
            self.assertEqual(after_by[tid]["resource"], before_by[tid]["resource"])
            self.assertEqual(after_by[tid]["start"], before_by[tid]["start"])

    def test_frozen_task_conflict_is_reported_and_resolved(self):
        before = services._baseline_from_file(RELIEF)  # M5 is R2 2.5-6.0, collides with R2 down 2-7
        scenario = services.get_scenario(RELIEF, "s1")
        res = scheduler.solve_reschedule(RELIEF, before, scenario, strategy="stable", frozen_tasks={"M5"})
        self.assertIn("M5", res["metrics"]["unfrozen_conflicts"])
        disr = scheduler.normalize_scenario(RELIEF, scenario)
        self.assertEqual(scheduler.validate_schedule(RELIEF, res, disruptions=disr, previous=before), [])

    def test_precedence_and_priority_dropping(self):
        mission = {
            "id": "prec-prio",
            "horizon_hours": 6,
            "resources": [{"id": "R1", "name": "A1", "status": "AVAILABLE"}],
            "tasks": [
                {"id": "P1", "name": "Prep", "duration": 2, "deadline": 3, "priority": 3},
                {"id": "P2", "name": "Sortie", "duration": 3, "deadline": 6, "priority": 3, "predecessors": ["P1"]},
                {"id": "LOW", "name": "Optional", "duration": 3, "deadline": 6, "priority": 1},
            ],
        }
        res = scheduler.solve_baseline(mission)
        self.assertEqual(res["status"], "OPTIMAL")
        self.assertEqual(scheduler.validate_schedule(mission, res), [])
        scheduled_ids = {a["task"] for a in res["assignments"]}
        self.assertEqual(scheduled_ids, {"P1", "P2"})
        self.assertEqual(res["dropped"], ["LOW"])

    def test_time_proximity_prefers_moving_later_task_over_early_task(self):
        mission = {
            "id": "prox",
            "horizon_hours": 10,
            "resources": [{"id": "R1", "name": "A1", "status": "AVAILABLE"}],
            "tasks": [
                {"id": "EARLY", "name": "Early", "duration": 2, "deadline": 10, "priority": 1},
                {"id": "LATE", "name": "Late", "duration": 2, "deadline": 10, "priority": 1},
            ],
        }
        prev = {
            "assignments": [
                {"task": "EARLY", "resource": "R1", "start": 1, "end": 3},
                {"task": "LATE", "resource": "R1", "start": 6, "end": 8},
            ],
            "dropped": [],
        }
        # Block [2, 3) overlapping EARLY? No — inject an urgent task that can be placed either at [1,3) or [6,8)
        # by giving it earliest_start=0 and forcing overlap with ONE of the two tasks? Even cleaner:
        # give EARLY and LATE identical duration/deadline/priority, add resource outage on nothing,
        # require an urgent task of duration 2 fitting at [2,4) vs [6,8) -> moving LATE preserves EARLY.
        # Add fixed block [0,1), [3,6), [8,10) so only [1,3) and [6,8) are usable!
        mission["resources"][0]["outages"] = [{"from": 0, "to": 1}, {"from": 3, "to": 6}, {"from": 8, "to": 10}]
        scenario = {
            "id": "u",
            "type": "New urgent mission",
            "urgent_task": {"id": "URG", "name": "Urgent", "duration": 2, "earliest_start": 1, "deadline": 9, "priority": 5},
        }
        res = scheduler.solve_reschedule(mission, prev, scenario, strategy="stable", weight=100)
        by_task = {a["task"]: a for a in res["assignments"]}
        self.assertIn("URG", by_task)
        self.assertIn("EARLY", by_task, "Early task should be preserved ahead of late task")
        self.assertIn("LATE", res["dropped"], "Late task has lower stability preference than early task")


class MetricsAndIntegrationTests(unittest.TestCase):
    def test_compare_and_delay_kpis_metrics(self):
        old = {
            "assignments": [
                {"task": "M1", "resource": "R1", "start": 0, "end": 3},
                {"task": "M2", "resource": "R1", "start": 3.5, "end": 6},
                {"task": "M3", "resource": "R1", "start": 7, "end": 10},
            ],
            "dropped": [],
        }
        new = {
            "assignments": [
                {"task": "M1", "resource": "R1", "start": 0, "end": 3},
                {"task": "M2", "resource": "R2", "start": 6.5, "end": 9},  # reassigned + shifted +3h, deadline 8 -> 1h late
            ],
            "dropped": ["M3"],
        }
        d = services.compare(RELIEF, old, new)
        self.assertEqual(d["total"], 3)
        self.assertEqual(d["changed_count"], 2)
        self.assertEqual(d["reassigned_count"], 1)
        self.assertEqual(d["dropped_count"], 1)
        self.assertEqual(d["total_shift_hours"], 3.0)
        self.assertEqual(d["stability_score"], 33)

        k = services.delay_kpis(RELIEF, new)
        self.assertEqual(k["total_delay"], 1.0)
        self.assertEqual(k["missed"], 1)
        self.assertEqual(k["dropped"], 1)
        self.assertEqual(k["scheduled"], 2)
        self.assertEqual(k["total_tasks"], len(RELIEF["tasks"]))

    def test_website_helpers_compatibility_all_missions_and_scenarios(self):
        for m in (RELIEF, PATROL, SUPPLY):
            before = services.baseline_schedule(m)
            scns = services.scenarios(m)
            self.assertEqual(len(scns), len(m["scenarios"]))
            self.assertTrue(all(s["available"] for s in scns))
            util = analytics_logic.utilisation(m, before)
            self.assertEqual(len(util), len(m["resources"]))

            for s in scns:
                outage = plan_logic.outage_of(s)
                for st in services.STRATEGIES:
                    after = services.replan(m, s["id"], st, weight=50)
                    self.assertIsNotNone(after)
                    self.assertNotEqual(after["solver"], "sample")
                    for key in ("solver", "status", "assignments", "dropped"):
                        self.assertIn(key, after)
                    diff = services.compare(m, before, after)
                    self.assertIn("stability_score", diff)
                    self.assertIn("total_shift_hours", diff)
                    self.assertEqual(diff["changed_count"], analytics_logic.moved_count(before, after))
                    kpis = services.delay_kpis(m, after)
                    for key in ("total_delay", "missed", "dropped"):
                        self.assertIn(key, kpis)
                    payload = plan_logic.chart_payload(m, before, after, diff, outage)
                    self.assertEqual(len(payload["resources"]), len(m["resources"]))
                    mine, removed = plan_logic.soldier_tasks(m, before, after, "R2")
                    self.assertIsInstance(mine, list)
                    self.assertIsInstance(removed, list)
                    sim = simulation_logic.build_model(m, after, {}, outage)
                    self.assertEqual(sim["horizon"], m["horizon_hours"])

    def test_invalid_inputs_return_none(self):
        self.assertIsNone(services.replan(RELIEF, "s1", "nonexistent_strategy"))
        self.assertIsNone(services.replan(RELIEF, "nonexistent_scenario", "stable"))


if __name__ == "__main__":
    unittest.main()
