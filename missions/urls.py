from django.urls import path

from . import analytics, approvals, simulation, views, weather

urlpatterns = [
    path("missions/", views.mission_select, name="mission_select"),
    path("missions/<slug:mission_id>/", views.mission_dashboard, name="mission_dashboard"),
    path("missions/<slug:mission_id>/disruptions/", views.mission_disruptions, name="mission_disruptions"),
    path("missions/<slug:mission_id>/disruptions/<slug:scenario_id>/inject/", views.inject, name="inject_disruption"),
    path("missions/<slug:mission_id>/compare/<slug:scenario_id>/", views.compare_view, name="compare"),
    path("missions/<slug:mission_id>/compare/<slug:scenario_id>/submit/", approvals.plan_submit, name="plan_submit"),
    path("disruptions/", views.disruptions_entry, name="disruptions"),
    path("replan/", views.replan_entry, name="replan"),
    path("approvals/", approvals.approvals, name="approvals"),
    path("approvals/<int:plan_id>/", approvals.plan_review, name="plan_review"),
    path("approvals/<int:plan_id>/decide/", approvals.plan_decide, name="plan_decide"),
    path("my-tasks/", approvals.my_tasks, name="my_tasks"),
    path("analytics/", analytics.analytics, name="analytics"),
    path("analytics/export/audit.csv", analytics.export_audit, name="export_audit"),
    path("analytics/export/plans.csv", analytics.export_plans, name="export_plans"),
    path("weather/", weather.weather, name="weather"),
    path("simulation/", simulation.simulation, name="simulation"),
    path("soon/<slug:slug>/", views.placeholder, name="placeholder"),
]