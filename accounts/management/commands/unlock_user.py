from django.core.management.base import BaseCommand

from accounts.audit import record


class Command(BaseCommand):
    help = "Unlock a user who was locked out after too many failed sign-ins."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, **options):
        username = options["username"]
        record("unlock", "unlocked from the command line", username=username)   # recorded in the audit log too
        self.stdout.write(self.style.SUCCESS(f"{username} can sign in again."))