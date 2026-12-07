#Create your views here.
from django.http import Http404
from django.shortcuts import render

from accounts.audit import log
from accounts.decorators import role_required
from accounts.roles import NAV

from . import data


@role_required()
def mission_select(request):
    return render(request, "missions/mission_select.html", {"missions": data.list_missions()})


@role_required()
def mission_dashboard(request, mission_id):
    m = data.get_mission(mission_id)
    if not m:
        raise Http404("Unknown mission")
    log(request, "view_mission", m["name"])          # audit trail: who opened what
    role = request.user.profile.role
    ctx = {
        "mission": m,
        "summary": data.summarise(m),
        "gantt_rows": data.gantt_rows(m),
        "resource_ids": [r["id"] for r in m["resources"]],
        "horizon": m["horizon_hours"],
        "can_replan": role in ("planner", "admin"),
        "can_see_scenarios": role in ("planner", "commander", "admin"),
    }
    return render(request, "missions/mission_dashboard.html", ctx)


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
