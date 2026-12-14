"""live/poller.py - one poll of every event whose live window is open.

Run once a minute, every day (Cloud Scheduler -> live/service.py in
production; the --loop flag locally). While a card is under way the service
polls again every LIVE_FAST_POLL_SECONDS within that minute (poll_minute), so a
result reaches the database within about 10 seconds of UFC.com posting it.
Each poll:

  1. finds events dated yesterday, today or tomorrow whose window is open
     (window_for). With no window open that one query is the whole poll: it
     writes nothing, and Cloud Run's request log is the record that it ran;
  2. fetches UFC.com once per event (one request covers the card) and ESPN once;
  3. reconciles them against our card (reconcile.py), writes live_bouts, and
     appends every changed field to live_bout_changes;
  4. writes one live_poll_log row per event.

Any error (a source down or unreadable, a disagreement past the limit, a
changed final result, a write that failed) fails the run after everything else
is recorded, so Cloud Scheduler marks it failed and the alert fires. Nothing
passes quietly. ESPN is only the cross-check: when it is down or unreadable,
UFC.com's statuses and results are still recorded, and even a poll that
crashes leaves a live_poll_log row saying so.

Run from backend/:
    python -m live.poller            # one poll
    python -m live.poller --loop     # every 60 seconds of (replay) clock time
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from core.config import settings
from live import sources
from live.db import engine
from live.reconcile import BoutState, OurBout, card_done, diff, espn_health, reconcile

OPENS_BEFORE = timedelta(minutes=15)
WINDOW_HOURS = 12
# No section times stored (the section-time refresh failed or found nothing):
# poll from FALLBACK_BEFORE the event date to FALLBACK_AFTER past it, so the
# card is covered wherever it is held. Polling still stops GRACE after the
# card settles, as in the normal window.
FALLBACK_BEFORE = timedelta(hours=12)
FALLBACK_AFTER = timedelta(hours=36)
GRACE = timedelta(minutes=20)
LOG_RETENTION_DAYS = 30


class PollFailed(RuntimeError):
    pass


def window_for(event_date, first_section: datetime | None) -> tuple[datetime, datetime]:
    """(opens, hard cap). Normally 15 minutes before the first section, for
    WINDOW_HOURS. Without section times, 12:00 UTC the day before the event
    date to 12:00 UTC the day after."""
    if first_section is not None:
        opens = first_section - OPENS_BEFORE
        return opens, opens + timedelta(hours=WINDOW_HOURS)
    midnight = datetime.combine(event_date, datetime.min.time(), tzinfo=timezone.utc)
    return midnight - FALLBACK_BEFORE, midnight + FALLBACK_AFTER


_STATE_COLS = ["upcoming_fight_id", "ufc_fight_id", "fighter_a_name", "fighter_b_name", "status", "bout_order",
               "segment", "segment_start_at", "raw_status", "live_round", "between_rounds", "outcome", "winner_side", "method",
               "end_round", "end_time", "result_first_seen_at", "espn_agrees", "disagreement_since",
               "hold_reason", "missing_polls", "corrected_at", "previous_result", "espn_status",
               "espn_winner_side", "espn_posted_at"]
_JSON_COLS = {"previous_result"}


def _load_previous(conn, event_id: str) -> list[BoutState]:
    rows = conn.execute(text(f"SELECT {', '.join(_STATE_COLS)} FROM live_bouts WHERE upcoming_event_id = :e"),
                        {"e": event_id}).mappings().all()
    return [BoutState(**dict(r)) for r in rows]


def _param(c: str) -> str:
    return f"CAST(:{c} AS JSONB)" if c in _JSON_COLS else f":{c}"


def _write_state(conn, event_id: str, s: BoutState, prev: BoutState | None, now: datetime) -> None:
    values = {k: v for k, v in asdict(s).items() if k in _STATE_COLS}
    for c in _JSON_COLS:
        values[c] = json.dumps(values[c]) if values[c] is not None else None
    values["e"] = event_id
    sets = ", ".join(f"{c} = {_param(c)}" for c in _STATE_COLS) + ", updated_at = now()"
    if s.upcoming_fight_id:
        where = "upcoming_event_id = :e AND upcoming_fight_id = :upcoming_fight_id"
    else:
        where = "upcoming_event_id = :e AND upcoming_fight_id IS NULL AND ufc_fight_id = :ufc_fight_id"
    if conn.execute(text(f"UPDATE live_bouts SET {sets} WHERE {where}"), values).rowcount == 0:
        conn.execute(text(f"INSERT INTO live_bouts (upcoming_event_id, {', '.join(_STATE_COLS)}) "
                          f"VALUES (:e, {', '.join(_param(c) for c in _STATE_COLS)})"), values)
    changed = diff(prev, s)
    if changed:
        conn.execute(text("""
            INSERT INTO live_bout_changes (changed_at, upcoming_event_id, upcoming_fight_id, ufc_fight_id,
                                           bout_label, changes)
            VALUES (:t, :e, :f, :u, :l, CAST(:c AS JSONB))
        """), {"t": now, "e": event_id, "f": s.upcoming_fight_id, "u": s.ufc_fight_id, "l": s.label,
               "c": json.dumps(changed)})


def _log(conn, polled_at, event_id, ok, ufc_http, espn_http, checked, changes, errors, warnings, started):
    conn.execute(text("""
        INSERT INTO live_poll_log (polled_at, upcoming_event_id, ok, ufc_http, espn_http, bouts_checked,
                                   changes, errors, duration_ms)
        VALUES (:t, :e, :ok, :u, :s, :n, CAST(:c AS JSONB), CAST(:err AS JSONB), :ms)
    """), {"t": polled_at, "e": event_id, "ok": ok, "u": ufc_http, "s": espn_http, "n": checked,
           "c": json.dumps(changes), "err": json.dumps({"errors": errors, "warnings": warnings}),
           "ms": int((time.monotonic() - started) * 1000)})


def active_events(conn, now: datetime) -> list[dict]:
    rows = conn.execute(text("""
        SELECT ue.id, ue.event_name, ue.date_proper, ue.ufc_event_fmid,
               MIN(uf.section_start_at) AS first_section,
               le.status AS live_status
        FROM upcoming_events ue
        JOIN upcoming_fights uf ON uf.event_id = ue.id
        LEFT JOIN live_events le ON le.upcoming_event_id = ue.id
        WHERE ue.date_proper BETWEEN CAST(:d AS date) - 1 AND CAST(:d AS date) + 1
        GROUP BY ue.id, le.status
    """), {"d": now.date()}).mappings().all()
    out = []
    for r in rows:
        opens, closes = window_for(r["date_proper"], r["first_section"])
        if r["live_status"] == "complete" or not (opens <= now < closes):
            continue
        out.append({**dict(r), "opens": opens, "closes": closes})
    return out


def under_way(states: list[BoutState]) -> bool:
    """A bout has started and the card has not settled: results can land any moment.

    Before the first bout is live this is False, so the hours before a card
    are polled once a minute, as is the grace period after it settles."""
    return any(s.status in ("in_progress", "final") for s in states) and not card_done(states)


def poll_event(conn, ev: dict, now: datetime, started: float) -> tuple[list[str], bool]:
    """Poll one event; returns its errors (already logged) and whether the card is under way."""
    errors: list[str] = []
    warnings: list[str] = []
    event_id = ev["id"]
    conn.execute(text("""
        INSERT INTO live_events (upcoming_event_id, event_name, event_date, ufc_event_fmid,
                                 window_opens_at, window_closes_at, first_polled_at)
        VALUES (:e, :n, :d, :f, :o, :c, :t)
        ON CONFLICT (upcoming_event_id) DO UPDATE
        SET ufc_event_fmid = EXCLUDED.ufc_event_fmid, window_opens_at = EXCLUDED.window_opens_at,
            window_closes_at = EXCLUDED.window_closes_at
    """), {"e": event_id, "n": ev["event_name"], "d": ev["date_proper"], "f": ev["ufc_event_fmid"],
           "o": ev["opens"], "c": ev["closes"], "t": now})
    live = conn.execute(text("SELECT * FROM live_events WHERE upcoming_event_id = :e"), {"e": event_id}).mappings().one()

    if ev["ufc_event_fmid"] is None:
        errors.append("no UFC.com event id stored (refresh_section_starts.py did not find it); cannot poll")
        _log(conn, now, event_id, False, None, None, 0, [], errors, warnings, started)
        return errors, False

    ufc = sources.fetch_ufc(ev["ufc_event_fmid"])
    if not ufc.ok:
        errors.append(f"UFC.com feed unavailable: {ufc.error}; card shows results pending")
        conn.execute(text("UPDATE live_events SET last_polled_at = :t, consecutive_failures = consecutive_failures + 1 "
                          "WHERE upcoming_event_id = :e"), {"t": now, "e": event_id})
        _log(conn, now, event_id, False, ufc.http_status, None, 0, [], errors, warnings, started)
        return errors, False
    try:
        bouts, live_fight, live_round, parse_warnings = sources.parse_ufc(ufc.doc)
    except ValueError as e:
        errors.append(f"UFC.com feed unreadable: {e}; card shows results pending")
        conn.execute(text("UPDATE live_events SET last_polled_at = :t, consecutive_failures = consecutive_failures + 1 "
                          "WHERE upcoming_event_id = :e"), {"t": now, "e": event_id})
        _log(conn, now, event_id, False, ufc.http_status, None, 0, [], errors, warnings, started)
        return errors, False
    warnings += parse_warnings

    espn = sources.fetch_espn(ev["date_proper"])
    espn_bouts, espn_problem = sources.read_espn(espn)
    espn_errors, espn_warnings = espn_health(espn.ok, espn_problem,
                                             live["last_espn_ok_at"] or live["first_polled_at"], now)
    errors += espn_errors
    warnings += espn_warnings

    ours = [OurBout(r["id"], r["fighter_a_name"] or "", r["fighter_b_name"] or "", r["position"])
            for r in conn.execute(text("""
                SELECT id, fighter_a_name, fighter_b_name, position FROM upcoming_fights
                WHERE event_id = :e AND (archived IS NULL OR archived = FALSE)
            """), {"e": event_id}).mappings()]
    previous = _load_previous(conn, event_id)
    result = reconcile(ours, bouts, espn_bouts, previous, now, live_fight, live_round,
                       espn_wait=timedelta(seconds=settings.live_espn_wait_seconds))
    errors += result.errors
    warnings += result.warnings
    prev_by_key = {p.key: p for p in previous}
    prev_by_ours = {p.upcoming_fight_id: p for p in previous if p.upcoming_fight_id}
    for s in result.states:
        prev = prev_by_key.get(s.key) or (prev_by_ours.get(s.upcoming_fight_id) if s.upcoming_fight_id else None)
        _write_state(conn, event_id, s, prev, now)

    done = card_done(result.states)
    since = (live["all_final_since"] or now) if done else None
    complete = done and now - since >= GRACE
    conn.execute(text("""
        UPDATE live_events
        SET last_polled_at = :t, last_ufc_ok_at = :t, consecutive_failures = 0,
            last_espn_ok_at = CASE WHEN :espn_ok THEN :t ELSE last_espn_ok_at END,
            all_final_since = :since,
            status = CASE WHEN :complete THEN 'complete' ELSE 'polling' END,
            completed_at = CASE WHEN :complete THEN :t ELSE NULL END
        WHERE upcoming_event_id = :e
    """), {"t": now, "espn_ok": espn_bouts is not None, "since": since, "complete": complete, "e": event_id})
    if complete:
        result.changes.append("card settled through the grace period; polling stops")
    _log(conn, now, event_id, not errors, ufc.http_status, espn.http_status, len(result.states),
         result.changes, errors, warnings, started)
    return errors, under_way(result.states) and not complete


def poll_once(now: datetime | None = None) -> dict:
    """Poll every open event once. Raises PollFailed after logging if anything went wrong."""
    started = time.monotonic()
    now = now or sources.now_from_clock()
    all_errors: list[str] = []
    fast = False
    with engine.connect() as conn:
        events = active_events(conn, now)
    if events:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM live_poll_log WHERE polled_at < :cut"),
                         {"cut": now - timedelta(days=LOG_RETENTION_DAYS)})
    for ev in events:
        # One transaction per event: a failure in one cannot undo another's record.
        try:
            with engine.begin() as conn:
                errors, ev_under_way = poll_event(conn, ev, now, started)
                all_errors += [f"{ev['event_name']}: {e}" for e in errors]
                fast = fast or ev_under_way
        except Exception as e:
            # Anything unforeseen rolled the event's poll back. Record that it
            # happened, in a transaction of its own, then fail the run.
            crash = f"poll crashed and was rolled back ({type(e).__name__}: {e})"
            with engine.begin() as conn:
                _log(conn, now, ev["id"], False, None, None, 0, [], [crash], [], started)
            all_errors.append(f"{ev['event_name']}: {crash}")
    summary = {"polled_at": now.isoformat(), "events": [e["event_name"] for e in events], "errors": all_errors,
               "under_way": fast}
    if all_errors:
        raise PollFailed("; ".join(all_errors))
    return summary


# The fast polls of one Scheduler minute start at 0, 10, .., 50 s. A poll takes
# about 1 s (median 993 ms, max 2 s on Dec 12, 2026), so the last ends around
# 52 s, before the next minute's request: the poller service takes one request
# at a time (max one instance, concurrency 1), so a run that spilled into the
# next minute would make Cloud Scheduler's next call wait or fail.
FAST_WINDOW_SECONDS = 50


def poll_minute(poll=None, sleep=time.sleep, clock=time.monotonic, interval: float | None = None) -> dict:
    """One Scheduler minute: poll once, then every `interval` seconds while a card is under way.

    Stops at the first failed poll (PollFailed propagates, so the run is marked
    failed and the next try is a minute later, never a burst of retries
    against a source that is down), when no card is under way, or when the
    next poll would start after FAST_WINDOW_SECONDS. Returns the last poll's
    summary with "polls", the number of polls this minute."""
    poll = poll or poll_once
    interval = settings.live_fast_poll_seconds if interval is None else interval
    start = clock()
    polls = 0
    while True:
        summary = poll()
        polls += 1
        offset = polls * interval
        if not summary.get("under_way") or interval <= 0 or offset > FAST_WINDOW_SECONDS:
            return {**summary, "polls": polls}
        sleep(max(0.0, start + offset - clock()))


def _print_latest(now: datetime) -> None:
    with engine.connect() as conn:
        for r in conn.execute(text("""
            SELECT polled_at, ok, upcoming_event_id, bouts_checked, changes, errors
            FROM live_poll_log WHERE polled_at = :t ORDER BY id
        """), {"t": now}).mappings():
            changes = r["changes"] or []
            errs = (r["errors"] or {}).get("errors", [])
            warns = (r["errors"] or {}).get("warnings", [])
            print(f"{r['polled_at']:%H:%M:%S}Z {'ok  ' if r['ok'] else 'FAIL'} "
                  f"{r['upcoming_event_id'] or '-':6} checked {r['bouts_checked']:2}  "
                  f"{len(changes)} change(s)", flush=True)
            for c in changes:
                print(f"    {c}", flush=True)
            for w in warns:
                print(f"    warning: {w}", flush=True)
            for e in errs:
                print(f"    ERROR: {e}", flush=True)


def _replay_clock() -> tuple[float, bool]:
    """(speed, finished) of the replay clock; (1.0, False) on real time."""
    import requests
    if not settings.live_clock_url:
        return 1.0, False
    try:
        info = requests.get(settings.live_clock_url, timeout=5).json()
        return float(info.get("speed") or 1.0), bool(info.get("finished"))
    except (requests.RequestException, ValueError):
        return 1.0, False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--loop", action="store_true", help="poll every --interval seconds of clock time")
    ap.add_argument("--interval", type=float, default=60, help="seconds of (replay) clock time between polls")
    args = ap.parse_args()
    failed = False
    while True:
        now = sources.now_from_clock()
        summary = None
        try:
            summary = poll_once(now)
        except PollFailed:
            failed = True
        _print_latest(now)
        if not args.loop:
            break
        speed, finished = _replay_clock()
        if finished and summary is not None and not summary["events"]:
            print("Replay finished and no event window is open; stopping.", flush=True)
            break
        time.sleep(args.interval / speed)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
