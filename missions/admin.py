from django.contrib import admin

from .models import PlanVersion


@admin.register(PlanVersion)
class PlanVersionAdmin(admin.ModelAdmin):
    list_display = ("id", "mission_name", "scenario_title", "strategy", "state", "submitted_by_name", "submitted_at", "decided_by_name")
    list_filter = ("state", "mission_name")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False                      # decisions are made on the website, not edited here
