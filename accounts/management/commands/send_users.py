from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from accounts.models import Profile

DEMO = [
    ("planner1", "planner", "Flight Ops"),
    ("commander1", "commander", "HQ"),
    ("soldier1", "soldier", "Alpha Wing"),
    ("admin1", "admin", "IT Cell"),
]


class Command(BaseCommand):
    help = "Create demo users (password: airops123). Demo only, never use in real life."

    def handle(self, *args, **options):
        User = get_user_model()
        for username, role, unit in DEMO:
            user, _ = User.objects.get_or_create(username=username)
            user.set_password("airops123")      # stored hashed, never as plain text
            user.save()
            Profile.objects.update_or_create(user=user, defaults={"role": role, "unit": unit})
            self.stdout.write(f"{username} -> {role}")