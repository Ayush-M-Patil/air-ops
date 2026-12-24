"""The simulation clock page: replay the mission day, hour by hour."""
from django.shortcuts import render

from accounts.audit import log
from accounts.decorators import role_required

from . import data, plan_logic, services, simulation_logic, weather_logic as wl
from .models import PlanVersion
from .weather import get_forecast


@role_required("planner", "admin")
def simulation(request):
    profile = request.user.profile
    allowed = [c for c in data.list_missions() if c["level"] <= profile.clearance]
    wanted = request.GET.get("mission") or request.session.get("mission_id")
    chosen = next((c for c in allowed if c["id"] == wanted), allowed[0] if allowed else None)
    m = data.get_mission(chosen["id"]) if chosen else None

    sim = request.GET.get("sim", "none")
    if sim not in wl.SIMULATIONS:
        sim = "none"
    plan_choice = request.GET.get("plan", "approved")
    fault = request.GET.get("fault") == "1"

    ctx = {"allowed": allowed, "chosen": chosen, "mission": m, "sims": wl.SIMULATIONS, "sim": sim,
           "plan_choice": plan_choice, "fault": fault, "model": None}
    if m:
        approved = (PlanVersion.objects.filter(mission_id=m["id"], state=PlanVersion.APPROVED)
                    .order_by("-decided_at").first())
        use_approved = plan_choice == "approved" and approved is not None
        schedule = approved.after if use_approved else services.baseline_schedule(m)

        forecast, source = {}, "sample"
        if m.get("bases"):
            forecast, source = get_forecast(m["bases"])
            forecast = wl.apply_simulation(forecast, sim)
            wl.annotate(forecast)

        breakdown = next((s for s in m.get("scenarios", []) if plan_logic.outage_of(s)), None)
        outage = plan_logic.outage_of(breakdown) if fault and breakdown else None

        request.session["mission_id"] = m["id"]
        log(request, "view_simulation", f"{m['name']}, plan {'#' + str(approved.pk) if use_approved else 'original'}, "
                                         f"fault {fault}, weather {sim}")
        ctx.update({
            "classification": data.classification_of(m), "approved": approved, "use_approved": use_approved,
            "source": source, "fault_title": breakdown["title"] if breakdown else "",
            "model": simulation_logic.build_model(m, schedule, forecast, outage),
        })
    return render(request, "missions/simulation.html", ctx)