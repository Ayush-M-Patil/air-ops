# AirOps: Resilient Mission Scheduling and Schedule Stability

AirOps is an academic software simulation (Engineering Design and Innovation, EDI-1). It builds a
mission schedule with Google OR-Tools CP-SAT, then repairs that schedule after a disruption
(breakdown, delay, urgent task, early return) while changing as little of the approved plan as possible.

**All data is synthetic. AirOps does not control real aircraft or weapons.**

## What it does
- Builds a baseline schedule for a mission (tasks, resources, deadlines, order rules).
- Simulates disruptions and re-plans with four strategies: **Right Shift, Affected Only, Full Re-solve, Stable**
  (Stable has a configurable stability weight that penalises changes to the approved plan).
- Shows before and after Gantt charts, changed assignments, delays and a stability score.
- Approval workflow: a planner submits a plan, a commander approves or rejects it with a comment,
  and soldiers see only their own approved tasks.
- Analytics (KPIs, CSV export), a weather page and a simulation replay page.
- An audit log of important actions, and mission classification levels (RESTRICTED, CONFIDENTIAL, SECRET).

## Roles and demo logins
Password for all demo users: `airops123` (demo only, change it for anything real).

| Username | Role | Clearance | What it can do |
|---|---|---|---|
| planner1 | Planner | 2 | Run baselines and disruptions, compare strategies, submit plans |
| commander1 | Commander | 3 | Review before/after, approve or reject, read analytics |
| soldier1 | Soldier | 1 | See own approved tasks and what changed |
| admin1 | Admin | 3 | Mission data, audit log, all dashboards |

On the login page, pick the role card first, then enter the username and password.

## Run it (Windows, Python 3.13)
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_users
python manage.py check_data
python manage.py runserver
```
Open http://127.0.0.1:8000. If the port is busy, use `python manage.py runserver 8001`.

**If `ortools` fails with "An Application Control policy has blocked this file" (WinError 4551):**
Windows Smart App Control is blocking the unsigned solver library. Turn Smart App Control off, or run
the project on another machine (or in WSL).

## Checks
```
python manage.py test accounts missions     # all automated tests
python manage.py check_data                 # validates every data file and referees every solver result
```
`check_data` builds the baseline for every mission, re-plans every scenario with every strategy and
passes each schedule through an independent checker (no overlaps, correct durations, resource types,
outages respected, order rules kept). Deadlines are soft in the solver, so late tasks are reported as
a count, not as errors.

## Project structure
```
accounts/     login, roles, clearance, lockout, audit log
missions/
  scheduler.py            CP-SAT model and the four strategies
  services.py             the functions the web pages call (baseline, replan, compare, KPIs)
  data.py                 loads mission files
  data_validation.py      checks mission files for wrong data
  schedule_checker.py     independent referee for schedules
  approvals.py, analytics.py, simulation.py, weather.py   the pages
data/missions/            6 synthetic mission files (JSON)
templates/, static/       pages, styles, images
DATA_GUIDE.md             how to write a mission file
```

## Security (what is implemented)
- Roles and clearance are checked on the server for every page; hidden menu items are not the protection.
- Account lockout after 5 failed logins for 15 minutes; sessions expire after 15 minutes of inactivity.
- CSRF protection, clickjacking protection and content-type sniffing protection are on.
- Audit log entries store the hash of the previous entry, so edits to old entries can be detected.

## Limitations
- Local demo only: SQLite database, Django development server, DEBUG on, localhost only.
- Login is Django username and password. Google sign-in, MFA and invitation-only signup are not built.
- Data is synthetic. Three older mission files still have scenarios without explicit numbers, so the
  solver guesses them (`check_data` lists these as warnings).
- Deadlines are soft by design: the Stable strategy may finish a task later to keep the plan steady.
- The weather page needs internet access.
- Results are simulated and are not measurements of any real system.

## Team
Ayush Mahajan (integration and delivery), Bhakti More (scheduling and optimisation),
Gyanesh Bansode (data and validation), Ayush Patil (frontend and visual analytics).
