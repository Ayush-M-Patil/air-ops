import threading

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import AuditLog
from .rules import GENESIS, check_chain, fingerprint

_lock = threading.Lock()      # so two requests can never write the "next" entry at the same instant


def record(action, detail="", user=None, username="", role="", ip=None):
    """Write one log entry and link it to the previous one."""
    with _lock, transaction.atomic():
        last = AuditLog.objects.exclude(entry_hash="").order_by("-id").first()
        prev = last.entry_hash if last else GENESIS
        ts = timezone.now()
        h = fingerprint(settings.SECRET_KEY, prev, ts, username, role, action, detail, ip)
        return AuditLog.objects.create(timestamp=ts, user=user, username=username, role=role, action=action,
                                       detail=detail, ip=ip, prev_hash=prev, entry_hash=h)


def log(request, action, detail="", user=None, username=""):
    """Call this from any view:  log(request, "run_solve", "Relief Airlift")."""
    if user is None and request.user.is_authenticated:
        user = request.user
    profile = getattr(user, "profile", None) if user else None
    return record(action, detail, user=user,
                  username=username or (user.username if user else ""),
                  role=profile.role if profile else "",
                  ip=request.META.get("REMOTE_ADDR"))


def verify_chain():
    """Re-check every protected entry. Returns (checked, problems)."""
    rows = AuditLog.objects.exclude(entry_hash="").order_by("id")
    return check_chain(settings.SECRET_KEY, rows)