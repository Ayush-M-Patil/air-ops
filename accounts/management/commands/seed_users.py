from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from accounts.models import Profile

# username, role, unit, clearance (1 RESTRICTED, 2 CONFIDENTIAL, 3 SECRET), crewed aircraft or vehicle
DEMO = [
    ("planner1", "planner", "Flight Ops", 2, ""),
    ("commander1", "commander", "HQ", 3, ""),
    ("soldier1", "soldier", "Alpha Wing", 1, "R2"),
    ("admin1", "admin", "IT Cell", 3, ""),
]


class Command(BaseCommand):
    help = "Create or update the demo users (password: airops123). Demo only, never use in real life."

    def handle(self, *args, **options):
        User = get_user_model()
        for username, role, unit, clearance, resource in DEMO:
            user, _ = User.objects.get_or_create(username=username)
            user.set_password("airops123")
            user.save()
            Profile.objects.update_or_create(
                user=user, defaults={"role": role, "unit": unit, "clearance": clearance, "resource": resource})
            self.stdout.write(f"{username} -> {role}, clearance {clearance}" + (f", crew of {resource}" if resource else ""))