"""Pure security rules. No Django imports here, so they are easy to test on their own."""
import hashlib
import hmac
import json
from datetime import timedelta
from datetime import timezone as dt_timezone
from math import ceil

GENESIS = "GENESIS"      # "previous fingerprint" of the very first protected log entry


def fingerprint(key, prev_hash, ts, username, role, action, detail, ip):
    """Keyed fingerprint (HMAC-SHA256) of one log entry plus the fingerprint of the entry before it."""
    stamp = ts.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")
    payload = json.dumps([prev_hash, stamp, username, role, action, detail, ip or ""],
                         separators=(",", ":"), ensure_ascii=True)
    return hmac.new(key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def check_chain(key, rows):
    """rows: log entries oldest first. Returns (how many were checked, list of problems)."""
    problems, prev, checked = [], GENESIS, 0
    for e in rows:
        if e.prev_hash != prev:
            problems.append(f"Entry {e.id}: the chain is broken here (an earlier entry was removed or changed).")
        expected = fingerprint(key, e.prev_hash, e.timestamp, e.username, e.role, e.action, e.detail, e.ip)
        if e.entry_hash != expected:
            problems.append(f"Entry {e.id}: its content was changed after it was written.")
        prev = e.entry_hash
        checked += 1
    return checked, problems


def minutes_until_unlock(failure_times, now, max_failed, lock_minutes):
    """failure_times: timestamps of recent failed sign-ins, newest first.
    Returns 0 if the account may sign in, otherwise the minutes left on the lock."""
    if len(failure_times) < max_failed:
        return 0
    unlock_at = failure_times[max_failed - 1] + timedelta(minutes=lock_minutes)
    seconds = (unlock_at - now).total_seconds()
    if seconds <= 0:
        return 0
    return max(1, ceil(seconds / 60))