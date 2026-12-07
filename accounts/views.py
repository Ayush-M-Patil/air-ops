from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .audit import log
from .roles import ROLES


def role_select(request):
    """The sign-in page (role cards + login form)."""
    if request.user.is_authenticated:
        return redirect("welcome")
    selected = request.GET.get("role", "")
    return render(request, "accounts/role_select.html",
                  {"roles": ROLES, "selected": selected if selected in ROLES else ""})


@require_POST
def login_view(request):
    username = request.POST.get("username", "").strip()
    password = request.POST.get("password", "")
    role = request.POST.get("role", "")
    back = f"{reverse('role_select')}?role={role}"      # returns to the page with the card still selected

    if role not in ROLES:
        messages.error(request, "Pick a role first.")
        return redirect("role_select")

    user = authenticate(request, username=username, password=password)
    if user is None:
        log(request, "login_failed", f"role={role}", username=username)
        messages.error(request, "Wrong username or password.")
        return redirect(back)

    profile = getattr(user, "profile", None)
    if profile is None or profile.role != role:
        log(request, "login_denied", f"tried role={role}", user=user)
        messages.error(request, f"This account is not a {ROLES[role]['label']}.")
        return redirect(back)

    login(request, user)
    log(request, "login", f"role={role}")
    return redirect("welcome")


@login_required
def welcome(request):
    profile = getattr(request.user, "profile", None)
    if profile is None:
        logout(request)
        messages.error(request, "This account has no role assigned. Ask an admin.")
        return redirect("role_select")
    return render(request, "accounts/welcome.html", {"role": profile.role, "info": ROLES[profile.role]})


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        log(request, "logout")           # log first, then sign out
    logout(request)
    return redirect("role_select")