from django.contrib import admin

from .models import AuditLog, Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "clearance", "unit")
    list_filter = ("role", "clearance")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "username", "role", "action", "detail", "ip", "fingerprint")
    list_filter = ("action", "role")
    search_fields = ("username", "detail")

    def fingerprint(self, obj):
        return obj.entry_hash[:10] or "(older entry)"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False