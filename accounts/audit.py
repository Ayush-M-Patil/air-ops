from .models import AuditLog


def log(request, action, detail="", user=None, username=""):
    """Call this anywhere to record an event. Later: log(request, "run_solve", "Relief Airlift")."""
    if user is None and request.user.is_authenticated:
        user = request.user
    profile = getattr(user, "profile", None) if user else None
    AuditLog.objects.create(
        user=user,
        username=username or (user.username if user else ""),
        role=profile.role if profile else "",
        action=action,
        detail=detail,
        ip=request.META.get("REMOTE_ADDR"),
    )