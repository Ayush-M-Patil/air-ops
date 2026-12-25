# AirOps data guide (mission files, validator, schedule checker)

## Mission file (`data/missions/<id>.json`)
Fields: `id` (lowercase, used in URLs), `name`, `status` (Planned/Active/Completed/On hold),
`priority` (Low/Medium/High), `classification` (RESTRICTED/CONFIDENTIAL/SECRET), `horizon_hours`,
`description`, `bases`, `resources`, `tasks`, `scenarios`, and an optional `baseline`.

* Resource: `id, name, type, status (AVAILABLE/IN_MISSION/MAINTENANCE/OUTAGE), health 0-100, fuel 0-100, image`.
* Task: `id, name, duration, deadline, priority 1-5`; optional `earliest_start, base, resource_type,
  required_resource, predecessors`.
* Scenario types and their explicit fields (always write them out, so nothing is guessed):
  * Resource breakdown: `resource, from, to`
  * Mission delay: `task, delay`
  * New urgent mission: `urgent_task` {id, name, duration, earliest_start, deadline, priority, resource_type}
  * Early return: `resource, available_until`

## Commands
* `python manage.py check_data` validates every file, then builds the baseline and re-plans every
  scenario with every strategy, and lets the independent checker referee each schedule.
* `python manage.py test accounts missions` runs all tests.

## Files
* `missions/data_validation.py` validates data files (errors = wrong data, warnings = risky or vague).
* `missions/schedule_checker.py` independent referee for schedules (does not use solver code).
* `missions/test_data_and_checker.py` tests for both and for every solver result.

## Data notes
* All data is synthetic (exercise-style), including the new datasets flood-survey, medical-shuttle
  and training-sorties.
* Deadlines are soft in the solver: it may finish a task late (penalised) to keep the plan stable.
  The checker reports late tasks separately from hard violations.
* patrol_rotation, relief_airlift and supply_convoy still have vague scenarios (no explicit numbers);
  `check_data` lists them as warnings.
