from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.audit import log
from accounts.decorators import role_required
from accounts.roles import LEVELS, NAV

from . import data, services


def _open_mission(request, mission_id):
    """Loads a mission and applies the clearance rule. Returns (mission, None) or (None, response)."""
    m = data.get_mission(mission_id)
    if not m:
        raise Http404("Unknown mission")
    profile = request.user.profile
    if data.level_of(m) > profile.clearance:               # "no read up"
        mine = LEVELS.get(profile.clearance, "RESTRICTED")
        cls = data.classification_of(m)
        log(request, "access_denied", f"classified mission {mission_id} ({cls}), clearance {mine}")
        reason = f"This mission is {cls}. Your clearance is {mine}."
        return None, render(request, "403.html", {"reason": reason}, status=403)
    return m, None


@role_required()
def mission_select(request):
    clearance = request.user.profile.clearance
    cards = []
    for m in data.list_missions():
        if m["level"] <= clearance:
            cards.append(m)
        else:
            cards.append({"locked": True, "classification": m["classification"]})
    return render(request, "missions/mission_select.html", {"missions": cards})


@role_required()
def mission_dashboard(request, mission_id):
    m, denied = _open_mission(request, mission_id)
    if denied:
        return denied
    request.session["mission_id"] = mission_id             # remembered for the sidebar links
    log(request, "view_mission", m["name"])
    role = request.user.profile.role
    ctx = {
        "mission": m,
        "classification": data.classification_of(m),
        "summary": data.summarise(m),
        "gantt_rows": data.gantt_rows(m),
        "resource_ids": [r["id"] for r in m["resources"]],
        "horizon": m["horizon_hours"],
        "can_replan": role in ("planner", "admin"),
        "can_see_scenarios": role in ("planner", "commander", "admin"),
    }
    return render(request, "missions/mission_dashboard.html", ctx)


@role_required("planner", "commander", "admin")
def disruptions_entry(request):
    """Sidebar link: go to the disruption center of the mission opened last."""
    mission_id = request.session.get("mission_id")
    if mission_id and data.get_mission(mission_id):
        return redirect("mission_disruptions", mission_id=mission_id)
    messages.info(request, "Open a mission first, then choose Disruptions.")
    return redirect("mission_select")


@role_required("planner", "admin")
def replan_entry(request):
    """Sidebar link: reopen the studio for the last disruption, or go and pick one."""
    last = request.session.get("last_compare")
    if last:
        return redirect("compare", mission_id=last[0], scenario_id=last[1])
    messages.info(request, "Inject a disruption first, then the re-plan studio opens.")
    return redirect("disruptions")


@role_required("planner", "commander", "admin")
def mission_disruptions(request, mission_id):
    m, denied = _open_mission(request, mission_id)
    if denied:
        return denied
    request.session["mission_id"] = mission_id
    return render(request, "missions/disruptions.html", {
        "mission": m, "classification": data.classification_of(m),
        "scenarios": services.scenarios(m),
    })


@role_required("planner", "commander", "admin")
@require_POST
def inject(request, mission_id, scenario_id):
    m, denied = _open_mission(request, mission_id)
    if denied:
        return denied
    s = services.get_scenario(m, scenario_id)
    if not s:
        raise Http404("Unknown scenario")
    log(request, "inject_disruption", f"{m['name']}: {s['title']}")
    url = reverse("compare", args=[mission_id, scenario_id])
    return redirect(f"{url}?strategy=stable&weight=100")


@role_required("planner", "commander", "admin")
def compare_view(request, mission_id, scenario_id):
    m, denied = _open_mission(request, mission_id)
    if denied:
        return denied
    scenario = services.get_scenario(m, scenario_id)
    if not scenario:
        raise Http404("Unknown scenario")

    strategy = request.GET.get("strategy", "stable")
    if strategy not in services.STRATEGIES:
        strategy = "stable"
    try:
        weight = int(request.GET.get("weight", 100))
    except ValueError:
        weight = 100
    weight = max(0, min(100, weight))

    results = {k: services.replan(m, scenario_id, k, weight) for k in services.STRATEGIES}
    if any(v is None for v in results.values()):
        messages.info(request, "There is no sample result for this scenario yet. It needs the real solver.")
        return redirect("mission_disruptions", mission_id=mission_id)

    request.session["mission_id"] = mission_id
    request.session["last_compare"] = [mission_id, scenario_id]

    before = services.baseline_schedule(m)
    after = results[strategy]
    diff = services.compare(m, before, after)
    names = {t["id"]: t["name"] for t in m["tasks"]}
    before_by = {a["task"]: a for a in before["assignments"]}

    table = []
    for key, label in services.STRATEGIES.items():
        d = services.compare(m, before, results[key])
        k = services.delay_kpis(m, results[key])
        table.append({"key": key, "label": label, "changed": d["changed_count"], "total": d["total"],
                      "delay": k["total_delay"], "missed": k["missed"], "dropped": k["dropped"],
                      "stability": d["stability_score"], "active": key == strategy})

    outage = None
    if scenario.get("type") == "Resource breakdown" and "resource" in scenario:
        outage = {"resource": scenario["resource"], "from": scenario["from"], "to": scenario["to"]}

    def listing(schedule):
        return [{"task": a["task"], "name": names[a["task"]], "resource": a["resource"],
                 "start": a["start"], "end": a["end"]} for a in schedule["assignments"]]

    payload = {
        "horizon": m["horizon_hours"], "resources": [r["id"] for r in m["resources"]], "outage": outage,
        "before": listing(before), "after": listing(after), "changed": [c["task"] for c in diff["changed"]],
        "dropped": [{"task": t, "name": names[t], "resource": before_by[t]["resource"],
                     "start": before_by[t]["start"], "end": before_by[t]["end"]} for t in after.get("dropped", [])],
    }
    trade = {"rows": services.tradeoff(m, scenario_id, before), "current": weight if strategy == "stable" else -1}

    label = services.STRATEGIES[strategy] + (f" (weight {weight})" if strategy == "stable" else "")
    log(request, "view_comparison", f"{m['name']}: {scenario['title']} ({label})")
    return render(request, "missions/compare.html", {
        "mission": m, "classification": data.classification_of(m), "scenario": scenario,
        "strategy": strategy, "strategy_label": label, "weight": weight, "strategies": services.STRATEGIES,
        "diff": diff, "kpi_before": services.delay_kpis(m, before), "kpi_after": services.delay_kpis(m, after),
        "table": table, "payload": payload, "trade": trade, "is_sample": after.get("solver") == "sample",
    })


@role_required()
def placeholder(request, slug):
    """Pages that are planned but not built yet. They still obey the role rules in roles.NAV."""
    item = next((n for n in NAV if n.get("slug") == slug), None)
    if item is None:
        raise Http404("Unknown page")
    if request.user.profile.role not in item["roles"]:
        log(request, "access_denied", request.path)
        return render(request, "403.html", status=403)
    return render(request, "missions/placeholder.html", {"title": item["label"]})