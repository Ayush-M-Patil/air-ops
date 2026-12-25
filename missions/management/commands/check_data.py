"""Run:  python manage.py check_data

1. Validates every mission file in data/missions (see missions/data_validation.py).
2. Builds the baseline schedule and re-plans every scenario with every strategy,
   then lets the independent referee (missions/schedule_checker.py) check each result.
Exit status is an error if anything is wrong, so it can also run before a demo.
"""
import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from missions import services
from missions.data_validation import validate_mission
from missions.schedule_checker import (check_schedule, disruptions_from_result,
                                       disruptions_from_scenario, late_tasks)


class Command(BaseCommand):
    help = "Validate mission data files and check every solver result."

    def add_arguments(self, parser):
        parser.add_argument("--no-solve", action="store_true", help="only validate the data files")

    def handle(self, *args, **opts):
        failures = 0
        for path in sorted(settings.AIROPS_DATA_DIR.glob("*.json")):
            try:
                mission = json.loads(path.read_text(encoding="utf-8"))
            except ValueError as exc:
                self.stdout.write(self.style.ERROR(f"{path.name}: not valid JSON ({exc})"))
                failures += 1
                continue
            errors, warnings = validate_mission(mission)
            status = self.style.ERROR("FAIL") if errors else self.style.SUCCESS("ok")
            self.stdout.write(f"{path.name}: data {status} ({len(errors)} errors, {len(warnings)} warnings)")
            for e in errors:
                self.stdout.write(self.style.ERROR(f"   error: {e}"))
            for w in warnings:
                self.stdout.write(self.style.WARNING(f"   warning: {w}"))
            failures += len(errors)
            if errors or opts["no_solve"]:
                continue

            base = services.baseline_schedule(mission)
            problems = [("baseline", p) for p in check_schedule(mission, base)]
            checked, late = 1, 0
            for sc in mission["scenarios"]:
                for strategy in services.STRATEGIES:
                    result = services.replan(mission, sc["id"], strategy)
                    found = disruptions_from_scenario(sc) or disruptions_from_result(result)
                    problems += [(f"{sc['id']}/{strategy}", p) for p in check_schedule(mission, result, found, base)]
                    late += len(late_tasks(mission, result))
                    checked += 1
            word = self.style.ERROR("FAIL") if problems else self.style.SUCCESS("ok")
            self.stdout.write(f"   solver {word}: {checked} schedules checked, {len(problems)} violations, "
                              f"{late} late tasks in total (deadlines are soft)")
            for where, p in problems:
                self.stdout.write(self.style.ERROR(f"   {where}: {p}"))
            failures += len(problems)
        if failures:
            raise CommandError(f"{failures} problem(s) found.")
        self.stdout.write(self.style.SUCCESS("All data and schedules are valid."))
