from django.urls import path

from . import views

urlpatterns = [
    path("", views.role_select, name="role_select"),
    path("login/", views.login_view, name="login"),
    path("welcome/", views.welcome, name="welcome"),
    path("logout/", views.logout_view, name="logout"),
    path("keepalive/", views.keepalive, name="keepalive"),
    path("audit/", views.audit_log, name="audit_log"),
]