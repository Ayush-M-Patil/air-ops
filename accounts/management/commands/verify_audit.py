from django.core.management.base import BaseCommand

from accounts.audit import verify_chain


class Command(BaseCommand):
    help = "Check that the audit log has not been edited and has no entries removed from the middle."

    def handle(self, *args, **options):
        checked, problems = verify_chain()
        if problems:
            self.stdout.write(self.style.ERROR(f"TAMPERING DETECTED ({len(problems)} problem(s)):"))
            for p in problems:
                self.stdout.write("  " + p)
        else:
            self.stdout.write(self.style.SUCCESS(f"OK: {checked} protected entries verified, chain intact."))