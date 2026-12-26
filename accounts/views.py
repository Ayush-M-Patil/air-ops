import uuid

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.conf import settings
from .audit import log, verify_chain
from .decorators import role_required
from .models import AuditLog
from .roles import ROLES
from .security import LOCK_MINUTES, attempts_left, lockout_minutes_left


def role_select(request):
    """The sign-in page (role cards + login form)."""
    if request.user.is_authenticated:
        return redirect("welcome")
    if request.GET.get("expired"):
        messages.info(request, "You were signed out because of inactivity. Please sign in again.")
    selected = request.GET.get("role", "")
    return render(request, "accounts/role_select.html",
                  {"roles": ROLES, "selected": selected if selected in ROLES else ""})


@require_POST
def login_view(request):
    username = request.POST.get("username", "").strip()
    password = request.POST.get("password", "")
    role = request.POST.get("role", "")
    back = f"{reverse('role_select')}?role={role}"

    if role not in ROLES:
        messages.error(request, "Pick a role first.")
        return redirect("role_select")

    # 1. Locked out? Refuse BEFORE checking the password, even if the password is right.
    wait = lockout_minutes_left(username)
    if wait:
        log(request, "login_locked", f"role={role}", username=username)
        messages.error(request, f"Too many failed attempts. This account is locked. Try again in about {wait} minute(s).")
        return redirect(back)

    # 2. Check the password.
    user = authenticate(request, username=username, password=password)
    if user is None:
        log(request, "login_failed", f"role={role}", username=username)
        left = attempts_left(username)
        if left == 0:
            messages.error(request, f"Too many failed attempts. This account is now locked for {LOCK_MINUTES} minutes.")
        else:
            messages.error(request, f"Wrong username or password. {left} attempt(s) left before the account is locked.")
        return redirect(back)

    # 3. Check the account really holds the role that was picked.
    profile = getattr(user, "profile", None)
    if profile is None or profile.role != role:
        log(request, "login_denied", f"tried role={role}", user=user)
        messages.error(request, f"This account is not a {ROLES[role]['label']}.")
        return redirect(back)

    login(request, user)
    request.session["auth_change_event"] = uuid.uuid4().hex
    log(request, "login", f"role={role}")
    return redirect("welcome")


@login_required
def welcome(request):
    profile = getattr(request.user, "profile", None)
    if profile is None:
        logout(request)
        messages.error(request, "This account has no role assigned. Ask an admin.")
        return redirect("role_select")
    auth_change_event = request.session.pop("auth_change_event", "")
    return render(request, "accounts/welcome.html", {
        "role": profile.role,
        "info": ROLES[profile.role],
        "auth_change_event": auth_change_event,
    })


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        log(request, "logout")
    logout(request)
    return redirect("role_select")


@login_required
def keepalive(request):
    """Called by the 'Stay signed in' button. Any request refreshes the session timer."""
    return HttpResponse(status=204)


@role_required("commander", "admin")
def audit_log(request):
    checked, problems = verify_chain()
    entries = AuditLog.objects.all()[:200]
    return render(request, "accounts/audit_log.html", {"entries": entries, "checked": checked, "problems": problems})