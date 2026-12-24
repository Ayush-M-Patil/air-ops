from django.core.management.base import BaseCommand

from accounts.audit import record
from missions.models import PlanVersion


class Command(BaseCommand):
    help = "Delete all saved plans (for repeating a demo). The audit log keeps its history."

    def handle(self, *args, **options):
        count = PlanVersion.objects.count()
        PlanVersion.objects.all().delete()
        record("reset_plans", f"{count} plan(s) deleted from the command line")
        self.stdout.write(self.style.SUCCESS(f"Deleted {count} plan(s)."))