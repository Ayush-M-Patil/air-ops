from django.conf import settings
from django.db import models
from django.utils import timezone

from .roles import LEVELS, ROLES


class Profile(models.Model):
    """Extra info for each user: which role they hold and how high their clearance is."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=20, choices=[(k, v["label"]) for k, v in ROLES.items()])
    unit = models.CharField(max_length=60, blank=True)
    clearance = models.PositiveSmallIntegerField(choices=list(LEVELS.items()), default=1)
    resource = models.CharField(max_length=20, blank=True, help_text="Aircraft or vehicle this person crews (demo mapping)")
    def __str__(self):
        return f"{self.user.username} ({self.role}, {LEVELS.get(self.clearance, '?')})"


class AuditLog(models.Model):
    """One row per event. Each row also stores a fingerprint that links it to the row before it."""
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    username = models.CharField(max_length=150, blank=True)
    role = models.CharField(max_length=20, blank=True)
    action = models.CharField(max_length=40)
    detail = models.TextField(blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    prev_hash = models.CharField(max_length=64, blank=True, default="")
    entry_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.timestamp:%Y-%m-%d %H:%M} {self.username} {self.action}"