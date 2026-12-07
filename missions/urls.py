from django.urls import path

from . import views

urlpatterns = [
    path("missions/", views.mission_select, name="mission_select"),
    path("missions/<slug:mission_id>/", views.mission_dashboard, name="mission_dashboard"),
    path("soon/<slug:slug>/", views.placeholder, name="placeholder"),
]