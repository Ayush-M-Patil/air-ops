"""Tests for the data validator, the independent schedule checker and the sample datasets."""
import json
from copy import deepcopy

from django.conf import settings
from django.test import SimpleTestCase

from . import data, services
from .data_validation import validate_mission
from .schedule_checker import (check_schedule, disruptions_from_result,
                               disruptions_from_scenario, late_tasks)

MISSIONS = list(data._load_all().values())


def tiny():
    """A small valid mission we can break on purpose."""
    return {
        "id": "tiny", "name": "Tiny", "status": "Planned", "priority": "Low", "classification": "RESTRICTED",
        "horizon_hours": 10, "description": "x",
        "bases": [{"id": "B", "name": "Base", "lat": 18.0, "lon": 73.0}],
        "resources": [{"id": "R1", "name": "A", "type": "TRANSPORT", "status": "AVAILABLE", "health": 90, "fuel": 80},
                      {"id": "R2", "name": "B", "type": "SURVEY", "status": "AVAILABLE", "health": 90, "fuel": 80}],
        "tasks": [{"id": "T1", "name": "one", "duration": 2, "deadline": 6, "priority": 2, "resource_type": "TRANSPORT"},
                  {"id": "T2", "name": "two", "duration": 2, "deadline": 9, "priority": 2, "predecessors": ["T1"]}],
        "scenarios": [{"id": "s1", "title": "fault", "type": "Resource breakdown", "resource": "R1", "from": 1, "to": 3}],
    }


def sched(*rows, dropped=()):
    return {"assignments": [{"task": t, "resource": r, "start": s, "end": e} for t, r, s, e in rows],
            "dropped": list(dropped)}


class DatasetTests(SimpleTestCase):
    def test_every_file_is_valid_json_with_no_errors(self):
        for path in settings.AIROPS_DATA_DIR.glob("*.json"):
            errors, _ = validate_mission(json.loads(path.read_text(encoding="utf-8")))
            self.assertEqual(errors, [], path.name)

    def test_at_least_six_missions_and_unique_ids(self):
        ids = [m["id"] for m in MISSIONS]
        self.assertGreaterEqual(len(ids), 6)
        self.assertEqual(len(ids), len(set(ids)))

    def test_new_datasets_have_explicit_scenarios(self):
        for mid in ("flood-survey", "medical-shuttle", "training-sorties"):
            _, warnings = validate_mission(data._load_all()[mid])
            self.assertEqual(warnings, [], mid)


class ValidatorTests(SimpleTestCase):
    def errors_after(self, change):
        m = tiny()
        change(m)
        return validate_mission(m)[0]

    def test_valid_mission_has_no_errors(self):
        self.assertEqual(validate_mission(tiny()), ([], []))

    def test_catches_bad_data(self):
        cases = {
            "duplicate task id": lambda m: m["tasks"].append(deepcopy(m["tasks"][0])),
            "deadline too early": lambda m: m["tasks"][0].update(deadline=1),
            "zero duration": lambda m: m["tasks"][0].update(duration=0),
            "fuel above 100": lambda m: m["resources"][0].update(fuel=140),
            "unknown base": lambda m: m["tasks"][0].update(base="Nowhere"),
            "unknown predecessor": lambda m: m["tasks"][1].update(predecessors=["T9"]),
            "predecessor loop": lambda m: m["tasks"][0].update(predecessors=["T2"]),
            "no resource of that type": lambda m: m["tasks"][0].update(resource_type="BOAT"),
            "bad classification": lambda m: m.update(classification="TOP"),
            "bad id for URL": lambda m: m.update(id="Bad Id!"),
            "scenario unknown resource": lambda m: m["scenarios"][0].update(resource="R9"),
            "scenario from after to": lambda m: m["scenarios"][0].update(**{"from": 5, "to": 2}),
            "too much work for the time": lambda m: m.update(horizon_hours=1),
            "missing field": lambda m: m.pop("description"),
        }
        for label, change in cases.items():
            with self.subTest(label):
                self.assertTrue(self.errors_after(change), label)

    def test_vague_scenario_gives_warning_not_error(self):
        m = tiny()
        m["scenarios"] = [{"id": "s1", "title": "fault", "type": "Resource breakdown"}]
        errors, warnings = validate_mission(m)
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)


class CheckerTests(SimpleTestCase):
    def test_valid_schedule_passes(self):
        self.assertEqual(check_schedule(tiny(), sched(("T1", "R1", 0, 2), ("T2", "R1", 2, 4))), [])

    def test_catches_broken_schedules(self):
        m = tiny()
        cases = {
            "overlap": sched(("T1", "R1", 0, 2), ("T2", "R1", 1, 3)),
            "wrong duration": sched(("T1", "R1", 0, 5), ("T2", "R1", 5, 7)),
            "wrong resource type": sched(("T1", "R2", 0, 2), ("T2", "R1", 2, 4)),
            "starts before predecessor ends": sched(("T1", "R1", 0, 2), ("T2", "R2", 1, 3)),
            "task vanished": sched(("T1", "R1", 0, 2)),
            "past the horizon": sched(("T1", "R1", 0, 2), ("T2", "R1", 9, 11)),
            "task twice": sched(("T1", "R1", 0, 2), ("T1", "R1", 3, 5), ("T2", "R1", 6, 8)),
        }
        for label, schedule in cases.items():
            with self.subTest(label):
                self.assertTrue(check_schedule(m, schedule), label)

    def test_catches_work_during_breakdown(self):
        m = tiny()
        outage = disruptions_from_scenario(m["scenarios"][0])
        bad = sched(("T1", "R1", 1, 3), ("T2", "R1", 3, 5))
        self.assertTrue(any("breakdown" in p for p in check_schedule(m, bad, outage)))
        good = sched(("T1", "R1", 3, 5), ("T2", "R1", 5, 7))
        self.assertEqual(check_schedule(m, good, outage), [])

    def test_catches_early_start_of_delayed_task(self):
        m = tiny()
        before = sched(("T1", "R1", 0, 2), ("T2", "R1", 2, 4))
        delay = [{"kind": "delay", "task": "T2", "delay": 2}]
        self.assertTrue(check_schedule(m, before, delay, previous=before))

    def test_late_tasks_reports_missed_deadlines(self):
        late = late_tasks(tiny(), sched(("T1", "R1", 5, 7), ("T2", "R1", 7, 9)))
        self.assertEqual(late, [("T1", 1.0)])


class SolverOutputTests(SimpleTestCase):
    """The solver builds schedules; the independent checker referees every one of them."""

    def test_baselines_are_valid_and_on_time(self):
        for m in MISSIONS:
            base = services.baseline_schedule(m)
            self.assertEqual(check_schedule(m, base), [], m["id"])
            self.assertEqual(late_tasks(m, base), [], m["id"])
            self.assertEqual(base["dropped"], [], m["id"])

    def test_every_strategy_on_every_scenario_is_valid(self):
        for m in MISSIONS:
            base = services.baseline_schedule(m)
            for sc in m["scenarios"]:
                for strategy in services.STRATEGIES:
                    with self.subTest(mission=m["id"], scenario=sc["id"], strategy=strategy):
                        result = services.replan(m, sc["id"], strategy)
                        found = disruptions_from_scenario(sc) or disruptions_from_result(result)
                        self.assertEqual(check_schedule(m, result, found, previous=base), [])

    def test_stable_never_changes_more_than_full_resolve(self):
        for m in MISSIONS:
            base = services.baseline_schedule(m)
            for sc in m["scenarios"]:
                with self.subTest(mission=m["id"], scenario=sc["id"]):
                    full = services.compare(m, base, services.replan(m, sc["id"], "full"))
                    stable = services.compare(m, base, services.replan(m, sc["id"], "stable", 100))
                    self.assertLessEqual(stable["changed_count"], full["changed_count"])
