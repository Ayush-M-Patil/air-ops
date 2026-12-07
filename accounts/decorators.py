from functools import wraps

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .audit import log


def role_required(*allowed):
    """Put above a view:  @role_required()  = any signed-in user with a role
                          @role_required("planner", "admin") = only these roles"""

    def decorator(view):
        @login_required                                  # not signed in -> sent to the sign-in page
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            profile = getattr(request.user, "profile", None)
            if profile is None or (allowed and profile.role not in allowed):
                log(request, "access_denied", request.path)     # every refusal is recorded
                return render(request, "403.html", status=403)
            return view(request, *args, **kwargs)

        return wrapper

    return decorator