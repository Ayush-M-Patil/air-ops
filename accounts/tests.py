import unittest
from collections import namedtuple
from datetime import datetime, timedelta, timezone

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import Profile
from .rules import GENESIS, check_chain, fingerprint, minutes_until_unlock

KEY = "test-key"
Row = namedtuple("Row", "id prev_hash entry_hash timestamp username role action detail ip")


def make_chain(n=4):
    rows, prev = [], GENESIS
    t0 = datetime(2026, 12, 7, 10, 0, 0, 123456, tzinfo=timezone.utc)
    for i in range(1, n + 1):
        ts = t0 + timedelta(seconds=i)
        h = fingerprint(KEY, prev, ts, "planner1", "planner", "login", f"event {i}", "127.0.0.1")
        rows.append(Row(i, prev, h, ts, "planner1", "planner", "login", f"event {i}", "127.0.0.1"))
        prev = h
    return rows


class ChainTests(unittest.TestCase):
    def test_untouched_chain_is_valid(self):
        checked, problems = check_chain(KEY, make_chain())
        self.assertEqual(checked, 4)
        self.assertEqual(problems, [])

    def test_changed_entry_is_detected(self):
        rows = make_chain()
        rows[1] = rows[1]._replace(detail="edited by attacker")
        _, problems = check_chain(KEY, rows)
        self.assertTrue(any("Entry 2" in p and "changed" in p for p in problems))

    def test_removed_entry_is_detected(self):
        rows = make_chain()
        del rows[1]
        _, problems = check_chain(KEY, rows)
        self.assertTrue(any("Entry 3" in p and "broken" in p for p in problems))

    def test_recomputing_a_hash_without_the_key_is_detected(self):
        rows = make_chain()
        e = rows[1]
        forged = fingerprint("wrong-key", e.prev_hash, e.timestamp, e.username, e.role, e.action, "edited", e.ip)
        rows[1] = e._replace(detail="edited", entry_hash=forged)
        _, problems = check_chain(KEY, rows)
        self.assertTrue(problems)


class LockoutTests(unittest.TestCase):
    now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)

    def fails(self, *minutes_ago):
        return [self.now - timedelta(minutes=m) for m in minutes_ago]       # newest first

    def test_not_locked_below_limit(self):
        self.assertEqual(minutes_until_unlock(self.fails(1, 2, 3, 4), self.now, 5, 15), 0)

    def test_locked_at_limit(self):
        self.assertEqual(minutes_until_unlock(self.fails(1, 2, 3, 4, 5), self.now, 5, 15), 10)

    def test_lock_ends_when_oldest_failure_ages_out(self):
        self.assertEqual(minutes_until_unlock(self.fails(1, 2, 3, 4, 16), self.now, 5, 15), 0)


class MultiTabLoginTests(TestCase):
    def test_login_notifies_other_tabs_and_refreshes_stale_csrf_forms(self):
        user = get_user_model().objects.create_user(username="planner1", password="test-password")
        Profile.objects.create(user=user, role="planner")
        client = Client(enforce_csrf_checks=True)

        client.get(reverse("role_select"))
        stale_token = client.cookies["csrftoken"].value
        login_response = client.post(reverse("login"), {
            "username": "planner1",
            "password": "test-password",
            "role": "planner",
            "csrfmiddlewaretoken": stale_token,
        })

        self.assertEqual(login_response.status_code, 302)
        self.assertNotEqual(client.cookies["csrftoken"].value, stale_token)

        stale_form_response = client.post(reverse("logout"), {
            "csrfmiddlewaretoken": stale_token,
        })
        self.assertEqual(stale_form_response.status_code, 403)

        welcome_response = client.get(reverse("welcome"))
        self.assertContains(welcome_response, 'localStorage.setItem("airops-auth-change",')
        self.assertContains(welcome_response, "airops-auth-change")
        self.assertNotIn("auth_change_event", client.session)


if __name__ == "__main__":
    unittest.main()