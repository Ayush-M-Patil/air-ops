# Create your models here.
from django.conf import settings
from django.db import models

from .roles import ROLES


class Profile(models.Model):
    """Extra info for each user: which role they hold."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=20, choices=[(k, v["label"]) for k, v in ROLES.items()])
    unit = models.CharField(max_length=60, blank=True)

    def __str__(self):
        return f"{self.user.username} ({self.role})"


class AuditLog(models.Model):
    """One row per event: who did what, and when."""
    timestamp = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    username = models.CharField(max_length=150, blank=True)   # kept even for failed logins
    role = models.CharField(max_length=20, blank=True)
    action = models.CharField(max_length=40)
    detail = models.TextField(blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.timestamp:%Y-%m-%d %H:%M} {self.username} {self.action}"