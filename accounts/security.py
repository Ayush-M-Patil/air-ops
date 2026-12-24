"""Sign-in lockout. Counts failed sign-ins from the audit log, so no extra table is needed."""
from django.conf import settings
from django.utils import timezone
from datetime import timedelta

from .models import AuditLog
from .rules import minutes_until_unlock

MAX_FAILED = getattr(settings, "AIROPS_MAX_FAILED_LOGINS", 5)
LOCK_MINUTES = getattr(settings, "AIROPS_LOCKOUT_MINUTES", 15)


def _recent_failures(username):
    """Failed sign-ins in the last LOCK_MINUTES, since the last successful sign-in or manual unlock."""
    since = timezone.now() - timedelta(minutes=LOCK_MINUTES)
    reset = (AuditLog.objects.filter(username__iexact=username, action__in=("login", "unlock"))
             .order_by("-timestamp").first())
    if reset and reset.timestamp > since:
        since = reset.timestamp
    return (AuditLog.objects.filter(username__iexact=username, action="login_failed", timestamp__gt=since)
            .order_by("-timestamp"))


def attempts_left(username):
    return max(0, MAX_FAILED - _recent_failures(username).count())


def lockout_minutes_left(username):
    times = list(_recent_failures(username).values_list("timestamp", flat=True)[:MAX_FAILED])
    return minutes_until_unlock(times, timezone.now(), MAX_FAILED, LOCK_MINUTES)