"""Adds the sidebar items, role, clearance, idle limit and approval badge to EVERY template automatically."""
from django.conf import settings
from django.urls import reverse

from .roles import LEVELS, NAV, ROLES


def airops(request):
    user = request.user
    profile = getattr(user, "profile", None) if user.is_authenticated else None
    if profile is None:
        return {}

    pending = 0
    if profile.role == "commander":                       # the commander sees how many plans wait for a decision
        from missions.models import PlanVersion           # imported here to avoid a start-up import loop
        pending = PlanVersion.objects.filter(state="pending", level__lte=profile.clearance).count()

    items = []
    for n in NAV:
        if profile.role not in n["roles"]:
            continue
        href = reverse(n["url"]) if "url" in n else reverse("placeholder", kwargs={"slug": n["slug"]})
        badge = pending if n.get("url") == "approvals" and pending else 0
        items.append({**n, "href": href, "active": request.path.startswith(href), "badge": badge})
    return {
        "nav_items": items,
        "my_role": profile.role,
        "role_info": ROLES[profile.role],
        "clearance_name": LEVELS.get(profile.clearance, "RESTRICTED"),
        "idle_seconds": settings.SESSION_COOKIE_AGE,
    }