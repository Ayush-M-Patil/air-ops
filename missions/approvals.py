"""Approval workflow: submit a plan, review it, approve or reject it, and the crew's own task list."""
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.audit import log
from accounts.decorators import role_required
from accounts.roles import LEVELS

from . import data, plan_logic, services
from .models import PlanVersion
from .views import _open_mission


def _plan_allowed(request, plan):
    """The clearance rule again, for a saved plan. Returns None if allowed, otherwise a 403 response."""
    mine = request.user.profile.clearance
    if plan.level > mine:
        log(request, "access_denied", f"plan #{plan.pk} ({LEVELS.get(plan.level, '?')}), clearance {LEVELS.get(mine, '?')}")
        reason = f"This plan belongs to a {LEVELS.get(plan.level, 'SECRET')} mission. Your clearance is {LEVELS.get(mine, 'RESTRICTED')}."
        return render(request, "403.html", {"reason": reason}, status=403)
    return None


@role_required("planner", "admin")
@require_POST
def plan_submit(request, mission_id, scenario_id):
    m, denied = _open_mission(request, mission_id)
    if denied:
        return denied
    scenario = services.get_scenario(m, scenario_id)
    if not scenario:
        raise Http404("Unknown scenario")

    strategy = request.POST.get("strategy", "stable")
    if strategy not in services.STRATEGIES:
        strategy = "stable"
    try:
        weight = max(0, min(100, int(request.POST.get("weight", 100))))
    except ValueError:
        weight = 100

    after = services.replan(m, scenario_id, strategy, weight)
    if after is None:
        messages.error(request, "There is no result for this scenario to submit yet.")
        return redirect("mission_disruptions", mission_id=mission_id)

    user = request.user
    with transaction.atomic():
        PlanVersion.objects.filter(mission_id=m["id"], state=PlanVersion.PENDING).update(state=PlanVersion.SUPERSEDED)
        plan = PlanVersion.objects.create(
            mission_id=m["id"], mission_name=m["name"], level=data.level_of(m),
            scenario_id=scenario_id, scenario_title=scenario["title"], strategy=strategy, weight=weight,
            note=request.POST.get("note", "").strip()[:300],
            before=services.baseline_schedule(m), after=after,
            submitted_by=user, submitted_by_name=user.username,
        )
    log(request, "plan_submitted", f"plan #{plan.pk}: {m['name']}, {scenario['title']} ({services.STRATEGIES[strategy]})")
    messages.success(request, f"Plan #{plan.pk} was sent to the commander for approval.")
    return redirect("plan_review", plan_id=plan.pk)


@role_required("planner", "commander", "admin")
def approvals(request):
    visible = PlanVersion.objects.filter(level__lte=request.user.profile.clearance)
    return render(request, "missions/approvals.html", {
        "pending": visible.filter(state=PlanVersion.PENDING),
        "history": visible.exclude(state=PlanVersion.PENDING)[:30],
        "strategies": services.STRATEGIES,
    })


@role_required("planner", "commander", "admin")
def plan_review(request, plan_id):
    plan = get_object_or_404(PlanVersion, pk=plan_id)
    denied = _plan_allowed(request, plan)
    if denied:
        return denied
    m = data.get_mission(plan.mission_id)
    if not m:
        raise Http404("The mission of this plan no longer exists")

    scenario = next((s for s in m.get("scenarios", []) if s["id"] == plan.scenario_id), None)
    diff = services.compare(m, plan.before, plan.after)
    payload = plan_logic.chart_payload(m, plan.before, plan.after, diff, plan_logic.outage_of(scenario))
    role = request.user.profile.role
    own = plan.submitted_by_id == request.user.id
    log(request, "view_plan", f"plan #{plan.pk}")
    return render(request, "missions/plan_review.html", {
        "plan": plan, "mission": m, "classification": data.classification_of(m), "diff": diff, "payload": payload,
        "kpi_before": services.delay_kpis(m, plan.before), "kpi_after": services.delay_kpis(m, plan.after),
        "strategy_label": services.STRATEGIES.get(plan.strategy, plan.strategy),
        "can_decide": role == "commander" and plan.state == PlanVersion.PENDING and not own,
        "is_own": own, "is_sample": plan.after.get("solver") == "sample",
    })


@role_required("commander")
@require_POST
def plan_decide(request, plan_id):
    plan = get_object_or_404(PlanVersion, pk=plan_id)
    denied = _plan_allowed(request, plan)
    if denied:
        return denied
    decision = request.POST.get("decision")
    comment = request.POST.get("comment", "").strip()[:300]
    back = redirect("plan_review", plan_id=plan.pk)

    if decision not in ("approve", "reject"):
        return back
    if plan.submitted_by_id == request.user.id:
        messages.error(request, "You cannot decide on a plan you submitted yourself.")
        return back
    if decision == "reject" and not comment:
        messages.error(request, "Please write a short reason when rejecting a plan.")
        return back

    new_state = PlanVersion.APPROVED if decision == "approve" else PlanVersion.REJECTED
    # One conditional UPDATE: it only succeeds if the plan is still pending, so two decisions can't collide.
    changed = PlanVersion.objects.filter(pk=plan.pk, state=PlanVersion.PENDING).update(
        state=new_state, decided_by=request.user, decided_by_name=request.user.username,
        decided_at=timezone.now(), decision_comment=comment)
    if not changed:
        messages.error(request, "This plan was already decided or replaced.")
        return back
    log(request, f"plan_{new_state}", f"plan #{plan.pk}: {plan.mission_name}. {comment}".strip())
    messages.success(request, f"Plan #{plan.pk} was {new_state}.")
    return back


@role_required("soldier")
def my_tasks(request):
    profile = request.user.profile
    m = data.get_mission(request.session.get("mission_id") or "")
    if not m or data.level_of(m) > profile.clearance:             # otherwise the first mission this person may open
        m = next((data.get_mission(c["id"]) for c in data.list_missions() if c["level"] <= profile.clearance), None)
    ctx = {"mission": m, "resource": profile.resource, "mine": [], "removed": [], "plan": None}
    if m and profile.resource:
        request.session["mission_id"] = m["id"]
        plan = (PlanVersion.objects.filter(mission_id=m["id"], state=PlanVersion.APPROVED)
                .order_by("-decided_at").first())
        current = plan.after if plan else services.baseline_schedule(m)
        previous = plan.before if plan else None
        ctx["mine"], ctx["removed"] = plan_logic.soldier_tasks(m, previous, current, profile.resource)
        ctx["plan"] = plan
        ctx["classification"] = data.classification_of(m)
        log(request, "view_my_tasks", f"{m['name']} ({profile.resource})")
    return render(request, "missions/my_tasks.html", ctx)