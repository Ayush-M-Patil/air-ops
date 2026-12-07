"""Adds the sidebar items and the user's role to EVERY template automatically."""
from django.urls import reverse

from .roles import NAV, ROLES


def airops(request):
    user = request.user
    profile = getattr(user, "profile", None) if user.is_authenticated else None
    if profile is None:
        return {}

    items = []
    for n in NAV:
        if profile.role not in n["roles"]:
            continue                                   # this role may not see this item
        href = reverse(n["url"]) if "url" in n else reverse("placeholder", kwargs={"slug": n["slug"]})
        items.append({**n, "href": href, "active": request.path.startswith(href)})
    return {"nav_items": items, "my_role": profile.role, "role_info": ROLES[profile.role]}