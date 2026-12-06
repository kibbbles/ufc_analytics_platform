"""The poller leaves a live_poll_log row for every poll, even one that crashes.

No database: the engine and the log writer are replaced, so this checks only
the poller's own bookkeeping around poll_event.
"""

from contextlib import contextmanager
from datetime import datetime, timezone

import pytest

from live import poller

NOW = datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc)
EVENT = {"id": "EV0001", "event_name": "UFC Fight Night: Test"}


@pytest.fixture
def logged(monkeypatch):
    rows = []

    class Conn:
        def execute(self, *args, **kwargs):
            pass      # the log-retention DELETE

    class Engine:
        @contextmanager
        def begin(self):
            yield Conn()

        connect = begin

    monkeypatch.setattr(poller, "engine", Engine())
    monkeypatch.setattr(poller, "active_events", lambda conn, now: [EVENT])
    monkeypatch.setattr(poller, "_log", lambda conn, polled_at, event_id, ok, u, s, n, changes, errors, warnings,
                        started: rows.append({"event_id": event_id, "ok": ok, "errors": errors}))
    return rows


def test_a_crashing_poll_is_logged_and_fails_the_run(logged, monkeypatch):
    def crash(conn, ev, now, started):
        raise KeyError("athlete")

    monkeypatch.setattr(poller, "poll_event", crash)
    with pytest.raises(poller.PollFailed, match="poll crashed"):
        poller.poll_once(NOW)
    assert logged == [{"event_id": "EV0001", "ok": False,
                       "errors": ["poll crashed and was rolled back (KeyError: 'athlete')"]}]
