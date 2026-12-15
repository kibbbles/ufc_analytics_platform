"""live/health.py: the fight-night report, with the database and gcloud stubbed.

Production's live tables are empty until a window opens, so these are the only
check of what the report prints mid-card: results hidden unless asked, held
results named, errors surfaced, and every problem turned into exit code 1.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from live import health

NOW = datetime(2026, 12, 12, 23, 30, tzinfo=timezone.utc)
FIRST = datetime(2026, 12, 12, 21, 0, tzinfo=timezone.utc)
EVENT = {"id": "PV7G94", "event_name": "UFC 335: Oliveira vs. Lopes", "date_proper": date(2026, 12, 12),
         "ufc_event_fmid": 1349, "first_section": FIRST, "bouts_on_card": 11}


def bout(order, a, b, status, **kw):
    base = {"bout_order": order, "fighter_a_name": a, "fighter_b_name": b, "status": status, "live_round": None,
            "hold_reason": None, "espn_agrees": None, "corrected_at": None, "outcome": None, "winner_side": None,
            "method": None, "end_round": None, "end_time": None}
    return {**base, **kw}


BOUTS = [
    bout(11, "Ana Silva", "Bea Costa", "final", outcome="win", winner_side="b", method="KO/TKO",
         end_round=2, end_time="3:12", espn_agrees=True),
    bout(10, "Cal Diaz", "Dan Evans", "final", outcome="win", winner_side="a", method="Decision - Unanimous",
         end_round=3, end_time="5:00", hold_reason="awaiting_espn"),
    bout(9, "Eli Ford", "Gus Hale", "in_progress", live_round=2),
    bout(8, "Ian Jones", "Kai Lee", "scheduled"),
]


class FakeConn:
    def close(self):
        pass


def install(monkeypatch, *, log, live_ev, bouts, requests, poll_job, trigger, execs):
    monkeypatch.setattr(health, "datetime", type("D", (datetime,), {"now": staticmethod(lambda tz=None: NOW)}))
    monkeypatch.setattr(health, "connect", lambda: FakeConn())
    monkeypatch.setattr(health, "pick_event", lambda conn, e, now: {
        **EVENT, "opens": FIRST - timedelta(minutes=15), "closes": FIRST + timedelta(hours=11, minutes=45)})

    def rows(conn, sql, params=None):
        if "FROM live_events" in sql:
            return [live_ev] if live_ev else []
        if "FROM live_poll_log" in sql:
            return log
        if "FROM live_bouts" in sql:
            return bouts
        raise AssertionError(sql)

    monkeypatch.setattr(health, "rows", rows)
    monkeypatch.setattr(health, "poll_requests", lambda since: [r for r in requests if r["at"] >= since])

    def gcloud(*args):
        if args[:3] == ("scheduler", "jobs", "describe"):
            if args[3] == health.POLL_JOB:
                return poll_job
            if trigger is None:
                raise health.CheckFailed(f"{args[3]} not found")
            return trigger
        if args[:3] == ("run", "jobs", "executions"):
            return execs
        raise AssertionError(args)

    monkeypatch.setattr(health, "gcloud", gcloud)


def healthy(**over):
    reqs = [{"at": NOW - timedelta(minutes=i, seconds=5), "status": 200} for i in range(15)]
    log = [{"polled_at": NOW - timedelta(minutes=i, seconds=5), "ok": True, "ufc_http": 200, "espn_http": 200,
            "bouts_checked": 11, "errors": {"errors": [], "warnings": []}, "duration_ms": 400} for i in range(15)]
    live_ev = {"status": "polling", "last_ufc_ok_at": NOW - timedelta(seconds=5),
               "last_espn_ok_at": NOW - timedelta(seconds=5), "consecutive_failures": 0}
    running = {"metadata": {"name": "kabes-maybes-recorder-abcde", "creationTimestamp": "2026-12-12T20:50:03Z"},
               "status": {"runningCount": 1, "conditions": [{"type": "Completed", "status": "Unknown"}]}}
    state = dict(log=log, live_ev=live_ev, bouts=BOUTS, requests=reqs,
                 poll_job={"state": "ENABLED", "lastAttemptTime": "2026-12-12T23:29:55Z", "status": {}},
                 trigger={"state": "ENABLED", "schedule": "50 20 12 12 *", "timeZone": "UTC",
                          "scheduleTime": "2027-12-12T20:50:00Z"},
                 execs=[running])
    state.update(over)
    return state


def test_healthy_mid_card_hides_winners(monkeypatch, capsys):
    install(monkeypatch, **healthy())
    assert health.report(None, spoilers=False) == 0
    out = capsys.readouterr().out
    assert "Window    OPEN" in out
    assert "2 with a result (1 shown, 1 held)" in out
    assert "result shown, cross-checked with ESPN" in out
    assert "result held (awaiting_espn)" in out
    assert "in progress, R2" in out
    assert "RUNNING" in out
    assert "No problems found." in out
    for spoiler in ("KO/TKO", "Unanimous", "3:12"):
        assert spoiler not in out


def test_spoilers_show_winner_and_method(monkeypatch, capsys):
    install(monkeypatch, **healthy())
    health.report(None, spoilers=True)
    out = capsys.readouterr().out
    assert "Bea Costa by KO/TKO, R2 3:12" in out


@pytest.mark.parametrize("over, problem", [
    ({"requests": [{"at": NOW - timedelta(minutes=10), "status": 200}]}, "the poller's last request was 10m"),
    ({"requests": [{"at": NOW - timedelta(seconds=30), "status": 500}]}, "did not return 200"),
    ({"log": []}, "has logged no poll for this event"),
    ({"execs": [{"metadata": {"name": "kabes-maybes-recorder-zzzzz", "creationTimestamp": "2026-12-12T20:50:03Z"},
                 "status": {"failedCount": 1, "completionTime": "2026-12-12T21:00:00Z"}}]}, "is FAILED"),
    ({"execs": [{"metadata": {"name": "kabes-maybes-recorder-tfv2h", "creationTimestamp": "2026-12-05T23:02:04Z"},
                 "status": {"succeededCount": 1}}]}, "the recorder has not started tonight"),
    ({"trigger": {"state": "PAUSED", "schedule": "50 20 12 12 *", "timeZone": "UTC"}}, "is PAUSED"),
])
def test_each_problem_fails_the_check(monkeypatch, capsys, over, problem):
    install(monkeypatch, **healthy(**over))
    assert health.report(None, spoilers=False) == 1
    out = capsys.readouterr().out
    assert "Problems" in out and problem in out


def test_no_recording_planned_is_not_a_problem(monkeypatch, capsys):
    """Fight nights are no longer recorded: no trigger for the event means no recording is expected."""
    old = [{"metadata": {"name": "kabes-maybes-recorder-tfv2h", "creationTimestamp": "2026-12-05T23:02:04Z"},
            "status": {"succeededCount": 1}}]
    install(monkeypatch, **healthy(trigger=None, execs=old))
    assert health.report(None, spoilers=False) == 0
    out = capsys.readouterr().out
    assert "not found" in out and "No problems found." in out


def test_poll_errors_are_listed(monkeypatch, capsys):
    state = healthy()
    state["log"][0] = {**state["log"][0], "ok": False, "ufc_http": 502,
                       "errors": {"errors": ["UFC.com HTTP 502"], "warnings": []}}
    install(monkeypatch, **state)
    assert health.report(None, spoilers=False) == 1
    out = capsys.readouterr().out
    assert "UFC.com HTTP 502" in out and "1 poll error(s) in the last 15 minutes" in out
