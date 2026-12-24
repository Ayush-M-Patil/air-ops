"""Analytics page and CSV downloads."""
import csv
from datetime import timedelta
from datetime import timezone as dt_timezone

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from accounts.audit import log
from accounts.decorators import role_required
from accounts.models import AuditLog

from . import analytics_logic as al
from . import data, services
from .models import PlanVersion

BENCH = [("Right shift", "right_shift", 100), ("Affected only", "affected_only", 100),
         ("From scratch", "full", 100), ("Stable, weight 50", "stable", 50), ("Stable, weight 100", "stable", 100)]


@role_required("planner", "commander", "admin")
def analytics(request):
    profile = request.user.profile
    can_audit = profile.role in ("commander", "admin")

    # ---- which mission to chart (only missions this person may open) ----
    allowed = [c for c in data.list_missions() if c["level"] <= profile.clearance]
    wanted = request.GET.get("mission") or request.session.get("mission_id")
    chosen = next((c for c in allowed if c["id"] == wanted), allowed[0] if allowed else None)
    m = data.get_mission(chosen["id"]) if chosen else None

    # ---- plans (real numbers from the database) ----
    plans = PlanVersion.objects.filter(level__lte=profile.clearance)
    by_state = {r["state"]: r["n"] for r in plans.values("state").annotate(n=Count("id"))}
    decided = list(plans.filter(state__in=("approved", "rejected"), decided_at__isnull=False)
                   .values_list("state", "submitted_at", "decided_at"))
    stats = al.decision_stats(decided)
    plan_counts = {s: by_state.get(s, 0) for s in ("pending", "approved", "rejected", "superseded")}

    # ---- mission charts ----
    util, bench = [], None
    if m:
        util = al.utilisation(m, services.baseline_schedule(m))
        scn = next((s for s in services.scenarios(m) if s["available"]), None)
        if scn:
            before, rows = services.baseline_schedule(m), []
            for label, strategy, weight in BENCH:
                s = services.replan(m, scn["id"], strategy, weight)
                d, k = services.compare(m, before, s), services.delay_kpis(m, s)
                rows.append({"label": label, "moved": d["changed_count"], "delay": k["total_delay"],
                             "stability": d["stability_score"], "dropped": k["dropped"]})
            bench = {"title": scn["title"], "rows": rows}

    # ---- security activity (commander and admin only) ----
    activity, last_day = None, {"failed": 0, "denied": 0, "signins": 0}
    if can_audit:
        today = timezone.localdate()
        days = [today - timedelta(days=i) for i in range(6, -1, -1)]
        since = timezone.now() - timedelta(days=7)
        rows = (AuditLog.objects.filter(timestamp__gte=since).annotate(day=TruncDate("timestamp"))
                .values("day", "action").annotate(n=Count("id")))
        activity = al.pivot_activity(list(rows), days)
        recent = AuditLog.objects.filter(timestamp__gte=timezone.now() - timedelta(hours=24))
        last_day = {"failed": recent.filter(action__in=("login_failed", "login_locked")).count(),
                    "denied": recent.filter(action__in=("access_denied", "login_denied")).count(),
                    "signins": recent.filter(action="login").count()}

    payload = {"plans": plan_counts, "activity": activity, "util": util, "bench": bench}
    return render(request, "missions/analytics.html", {
        "allowed": allowed, "chosen": chosen, "mission": m,
        "classification": data.classification_of(m) if m else "",
        "plan_counts": plan_counts, "total_plans": sum(plan_counts.values()), "stats": stats,
        "avg_decision": al.human_duration(stats["avg_seconds"]) if stats["avg_seconds"] is not None else "-",
        "can_audit": can_audit, "last_day": last_day, "payload": payload,
    })


def _csv_response(name):
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{name}_{timezone.now():%Y%m%d_%H%M}.csv"'
    return resp


def _utc(ts):
    return ts.astimezone(dt_timezone.utc).strftime("%Y-%m-%d %H:%M:%S") if ts else ""


@role_required("commander", "admin")
def export_audit(request):
    log(request, "export_audit", "audit log downloaded as CSV")
    resp = _csv_response("airops_audit")
    w = csv.writer(resp)
    w.writerow(["id", "time_utc", "user", "role", "action", "detail", "ip", "fingerprint"])
    for e in AuditLog.objects.order_by("id").iterator():
        w.writerow([e.id, _utc(e.timestamp), al.csv_safe(e.username), al.csv_safe(e.role), al.csv_safe(e.action),
                    al.csv_safe(e.detail), e.ip or "", e.entry_hash])
    return resp


@role_required("planner", "commander", "admin")
def export_plans(request):
    log(request, "export_plans", "plans downloaded as CSV")
    resp = _csv_response("airops_plans")
    w = csv.writer(resp)
    w.writerow(["id", "mission", "disruption", "strategy", "weight", "state", "submitted_by", "submitted_utc",
                "decided_by", "decided_utc", "decision_comment", "tasks_moved"])
    for p in PlanVersion.objects.filter(level__lte=request.user.profile.clearance).order_by("id"):
        w.writerow([p.id, al.csv_safe(p.mission_name), al.csv_safe(p.scenario_title), p.strategy, p.weight, p.state,
                    al.csv_safe(p.submitted_by_name), _utc(p.submitted_at), al.csv_safe(p.decided_by_name),
                    _utc(p.decided_at), al.csv_safe(p.decision_comment), al.moved_count(p.before, p.after)])
    return resp