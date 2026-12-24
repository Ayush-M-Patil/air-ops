from django.conf import settings
from django.db import models
from django.utils import timezone


class PlanVersion(models.Model):
    """A re-plan that a planner submitted. A commander approves or rejects it."""

    PENDING, APPROVED, REJECTED, SUPERSEDED = "pending", "approved", "rejected", "superseded"
    STATES = [(PENDING, "Pending approval"), (APPROVED, "Approved"),
              (REJECTED, "Rejected"), (SUPERSEDED, "Replaced by a newer plan")]

    mission_id = models.CharField(max_length=60, db_index=True)
    mission_name = models.CharField(max_length=120)
    level = models.PositiveSmallIntegerField(default=3)           # classification level when submitted
    scenario_id = models.CharField(max_length=20)
    scenario_title = models.CharField(max_length=160)
    strategy = models.CharField(max_length=20)
    weight = models.PositiveSmallIntegerField(default=100)
    note = models.CharField(max_length=300, blank=True)
    before = models.JSONField()                                   # the plan before the disruption (snapshot)
    after = models.JSONField()                                    # the proposed plan (snapshot)
    state = models.CharField(max_length=12, choices=STATES, default=PENDING, db_index=True)

    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="submitted_plans")
    submitted_by_name = models.CharField(max_length=150)
    submitted_at = models.DateTimeField(default=timezone.now)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="decided_plans")
    decided_by_name = models.CharField(max_length=150, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_comment = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-submitted_at"]

    def __str__(self):
        return f"Plan #{self.pk} {self.mission_name} ({self.state})"
