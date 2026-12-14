"""live/replay/e2e_schema.py - a schema of its own for the deployed end-to-end test.

The deployed test runs the real path (Cloud Scheduler -> poller service ->
replayed feeds -> database) against the Dec 5 2026 recording. It must not touch
production rows, so it gets its own schema in the same database: copies of the
upcoming_* tables the poller reads, holding the Dec 5 card from the fixture,
and the live_ tables from migrations 013, 020 and 025. The poller service points at
it with LIVE_DB_SCHEMA (live/db.py), which sets search_path to that schema and
nothing else.

Run from backend/ (needs DATABASE_URL):
    python -m live.replay.e2e_schema create      # create live_e2e and load the card
    python -m live.replay.e2e_schema report      # what the poller has written there
    python -m live.replay.e2e_schema drop        # DROP SCHEMA live_e2e CASCADE
"""

from __future__ import annotations

import argparse
from datetime import datetime

from sqlalchemy import text

from db.database import engine
from live.db import SCHEMA_RE
from live.replay.recording import load
from live.replay.seed import MIGRATIONS, UPCOMING_DDL

SCHEMA = "live_e2e"
EVENT_ID = "E2E05"   # fits VARCHAR(6); never a real upcoming_events id (those are random 6-character ids)


def _check(schema: str) -> None:
    if not SCHEMA_RE.match(schema) or schema == "public":
        raise SystemExit(f"refusing schema {schema!r}")


def create(schema: str, recording: str) -> None:
    _check(schema)
    rec = load(recording)
    ev = rec.card["event"]
    with engine.begin() as conn:
        exists = conn.execute(text("SELECT 1 FROM information_schema.schemata WHERE schema_name = :s"),
                              {"s": schema}).first()
        if exists:
            raise SystemExit(f"schema {schema} already exists; drop it first")
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        conn.execute(text(f"SET LOCAL search_path TO {schema}"))
        conn.execute(text(UPCOMING_DDL))
        for m in MIGRATIONS:
            # The migrations hold their own BEGIN/COMMIT; inside this transaction
            # those are a warning and a no-op, so all of it commits or none does.
            sql = m.read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", "")
            conn.execute(text(sql))
        conn.execute(text("""
            INSERT INTO upcoming_events (id, event_name, date_proper, ufcstats_url, is_numbered, scraped_at,
                                         ufc_event_fmid)
            VALUES (:id, :n, :d, :u, FALSE, now(), :f)
        """), {"id": EVENT_ID, "n": f"E2E replay: {ev['event_name']}", "d": ev["date_proper"],
               "u": f"replay://{recording}", "f": ev["ufc_event_fmid"]})
        for i, f in enumerate(rec.card["fights"], start=1):
            conn.execute(text("""
                INSERT INTO upcoming_fights (id, event_id, fighter_a_name, fighter_b_name, fighter_a_url,
                    fighter_b_url, weight_class, is_title_fight, scraped_at, position, archived, section_start_at)
                VALUES (:id, :e, :a, :b, :au, :bu, :wc, :t, now(), :p, FALSE, :s)
            """), {"id": f"E2F{i:03d}", "e": EVENT_ID, "a": f["fighter_a_name"], "b": f["fighter_b_name"],
                   "au": f"replay://{i}/a", "bu": f"replay://{i}/b", "wc": f["weight_class"],
                   "t": f["is_title_fight"], "p": f["position"],
                   "s": datetime.fromisoformat(f["section_start_at"]) if f["section_start_at"] else None})
    print(f"Created schema {schema}: {ev['event_name']} as event {EVENT_ID} ({ev['date_proper']}), "
          f"{len(rec.card['fights'])} bouts, live_ tables from {', '.join(m.name for m in MIGRATIONS)}")


def report(schema: str) -> None:
    _check(schema)
    with engine.connect() as conn:
        conn.execute(text(f"SET search_path TO {schema}"))
        polls = conn.execute(text("""
            SELECT count(*) AS n, count(*) FILTER (WHERE ok) AS ok, min(polled_at) AS first, max(polled_at) AS last
            FROM live_poll_log
        """)).mappings().one()
        print(f"live_poll_log: {polls['n']} polls, {polls['ok']} ok, {polls['first']} to {polls['last']}")
        for r in conn.execute(text("""
            SELECT polled_at, ok, ufc_http, espn_http, bouts_checked, jsonb_array_length(changes) AS changes,
                   errors -> 'errors' AS errors
            FROM live_poll_log ORDER BY polled_at
        """)).mappings():
            print(f"  {r['polled_at']:%H:%M}Z {'ok  ' if r['ok'] else 'FAIL'} ufc {r['ufc_http']} espn {r['espn_http']} "
                  f"bouts {r['bouts_checked']} changes {r['changes']} {r['errors'] or ''}")
        ev = conn.execute(text("SELECT status, first_polled_at, completed_at FROM live_events")).mappings().all()
        print(f"live_events: {[dict(e) for e in ev]}")
        print("live_bouts:")
        for b in conn.execute(text("""
            SELECT fighter_a_name || ' vs ' || fighter_b_name AS bout, status, raw_status, outcome, winner_side,
                   method, end_round, end_time, result_first_seen_at, espn_agrees, espn_winner_side, hold_reason,
                   corrected_at
            FROM live_bouts ORDER BY bout_order
        """)).mappings():
            print(f"  {b['bout']}: {b['status']} ({b['raw_status']}) {b['outcome']} {b['winner_side']} {b['method']} "
                  f"R{b['end_round']} {b['end_time']} first seen {b['result_first_seen_at']:%H:%M}Z "
                  f"espn {b['espn_winner_side']} agrees {b['espn_agrees']} hold {b['hold_reason']} "
                  f"corrected {b['corrected_at']}" if b["result_first_seen_at"] else f"  {b['bout']}: {b['status']}")
        n = conn.execute(text("SELECT count(*) FROM live_bout_changes")).scalar()
        print(f"live_bout_changes: {n} rows")


def drop(schema: str) -> None:
    _check(schema)
    with engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
    print(f"Dropped schema {schema}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["create", "report", "drop"])
    ap.add_argument("--schema", default=SCHEMA)
    ap.add_argument("--recording", default="dec05")
    args = ap.parse_args()
    if args.action == "create":
        create(args.schema, args.recording)
    elif args.action == "report":
        report(args.schema)
    else:
        drop(args.schema)


if __name__ == "__main__":
    main()
