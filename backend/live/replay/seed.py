"""live/replay/seed.py - load the replay card into the local replay database.

Rebuilds the schema the live path needs (upcoming_* as in production, plus
migration 013's live_ tables) and inserts UFC Fight Night: Prochazka vs.
Stirling as today's card: our fighter names, predictions and odds from
fixtures/nov21_card.json, section start times from the UFC.com fixture, all
moved to today's date with the same times of day, as the replay server does.

It drops and recreates the public schema, so it refuses any database that is
not on this machine.

Run from backend/ after `docker compose -f live/replay/docker-compose.yml up -d`:
    python -m live.replay.seed
    python -m live.replay.seed --recording dec05   # a recorded night as today's card,
                                                   # for server.py --recording dec05 --today
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import create_engine, text

from live.replay.rebuild import FIXTURES, load_nov21
from live.sources import orientation

DEFAULT_URL = "postgresql://postgres:replay@127.0.0.1:54329/kabes_replay"
_MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "db" / "migrations"
MIGRATIONS = [_MIGRATIONS_DIR / "013_live_results.sql", _MIGRATIONS_DIR / "020_live_corrections_and_changes.sql",
              _MIGRATIONS_DIR / "025_live_between_rounds.sql"]


def new_event_id() -> str:
    """A fresh id per seed. The page keeps each viewer's spoiler reveals per event
    id, so reusing one id would carry the last replay's reveals into the next."""
    import secrets
    return "R" + secrets.token_hex(3)[:5].upper()

# The upcoming_* columns the site and the poller read, with production's types.
# tests/test_live_replay_schema.py checks these against production so the
# replay cannot drift from the real schema.
UPCOMING_DDL = """
CREATE TABLE upcoming_events (
    id             VARCHAR(6) PRIMARY KEY,
    event_name     TEXT,
    date_proper    DATE,
    location       TEXT,
    ufcstats_url   TEXT UNIQUE,
    is_numbered    BOOLEAN,
    scraped_at     TIMESTAMPTZ,
    ufc_event_fmid INTEGER,
    espn_event_id  TEXT
);
CREATE TABLE upcoming_fights (
    id               VARCHAR(6) PRIMARY KEY,
    event_id         VARCHAR(6) REFERENCES upcoming_events(id),
    fighter_a_name   TEXT,
    fighter_b_name   TEXT,
    fighter_a_id     TEXT,
    fighter_b_id     TEXT,
    fighter_a_url    TEXT,
    fighter_b_url    TEXT,
    weight_class     TEXT,
    is_title_fight   BOOLEAN,
    is_interim_title BOOLEAN,
    is_bmf           BOOLEAN NOT NULL DEFAULT FALSE,
    ufcstats_url     TEXT,
    scraped_at       TIMESTAMPTZ,
    position         INTEGER,
    archived         BOOLEAN,
    odds_a           INTEGER,
    odds_b           INTEGER,
    implied_prob_a   DOUBLE PRECISION,
    implied_prob_b   DOUBLE PRECISION,
    odds_scraped_at  TIMESTAMPTZ,
    section_start_at TIMESTAMPTZ,
    espn_competition_id TEXT
);
CREATE TABLE upcoming_predictions (
    id               VARCHAR(6) PRIMARY KEY,
    fight_id         VARCHAR(6) UNIQUE REFERENCES upcoming_fights(id),
    model_version    TEXT,
    win_prob_a       DOUBLE PRECISION,
    win_prob_b       DOUBLE PRECISION,
    method_ko_tko    DOUBLE PRECISION,
    method_sub       DOUBLE PRECISION,
    method_dec       DOUBLE PRECISION,
    features_json    JSONB,
    feature_hash     TEXT,
    predicted_at     TIMESTAMPTZ,
    pipeline_version TEXT,
    explanation_json   JSONB,
    explanation_status TEXT,
    height_a_inches  DOUBLE PRECISION,
    height_b_inches  DOUBLE PRECISION,
    reach_a_inches   DOUBLE PRECISION,
    reach_b_inches   DOUBLE PRECISION,
    win_streak_a     INTEGER,
    win_streak_b     INTEGER
);
"""


def _check_local(url: str) -> None:
    host = urlparse(url).hostname
    if host not in ("127.0.0.1", "localhost", "::1"):
        sys.exit(f"Refusing to seed {host}: this drops the schema and only runs against a local database.")


def seed(url: str = DEFAULT_URL) -> None:
    _check_local(url)
    today = datetime.now(timezone.utc).date()
    rebuild = load_nov21()
    rebuild = load_nov21(shift_days=(today - rebuild.window_start.date()).days)
    feed = rebuild.ufc_at(rebuild.shifted_window[0])["LiveEventDetail"]["FightCard"]
    card = json.loads((FIXTURES / "nov21_card.json").read_text(encoding="utf-8"))
    event_id = new_event_id()

    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
        conn.execute(text(UPCOMING_DDL))
        for migration in MIGRATIONS:
            conn.connection.cursor().execute(migration.read_text(encoding="utf-8"))
        conn.execute(text("""
            INSERT INTO upcoming_events (id, event_name, date_proper, location, ufcstats_url, is_numbered,
                                         scraped_at, ufc_event_fmid)
            VALUES (:id, :n, :d, :l, 'replay://nov21', FALSE, now(), :f)
        """), {"id": event_id, "n": card["event_name"], "d": today, "l": card["location"],
               "f": card["ufc_event_fmid"]})

        fights = list(card["fights"])
        # The UFC.com card has one bout our archive never held (no prediction):
        # add it so the replay card matches what the site showed that week.
        for b in feed:
            names = [f"{x['Name']['FirstName']} {x['Name']['LastName']}".strip() for x in b["Fighters"]]
            if not any(orientation(f["fighter_a_name"], f["fighter_b_name"], *names) for f in fights):
                fights.append({"fighter_a_name": names[0], "fighter_b_name": names[1], "weight_class": (b.get("WeightClass") or {}).get("Description"),
                               "win_prob_a": None})

        for i, f in enumerate(fights, start=1):
            b = next(b for b in feed if orientation(
                f["fighter_a_name"], f["fighter_b_name"],
                *[f"{x['Name']['FirstName']} {x['Name']['LastName']}".strip() for x in b["Fighters"]]))
            fid = f"RP{i:04d}"
            conn.execute(text("""
                INSERT INTO upcoming_fights (id, event_id, fighter_a_name, fighter_b_name, fighter_a_id, fighter_b_id,
                    fighter_a_url, fighter_b_url, weight_class, is_title_fight, is_interim_title, scraped_at,
                    position, archived, odds_a, odds_b, implied_prob_a, implied_prob_b, section_start_at)
                VALUES (:id, :e, :a, :b, :aid, :bid, :au, :bu, :wc, FALSE, FALSE, now(), :pos, FALSE,
                        :oa, :ob, :ia, :ib, :start)
            """), {"id": fid, "e": event_id, "a": f["fighter_a_name"], "b": f["fighter_b_name"],
                   "aid": f.get("fighter_a_id"), "bid": f.get("fighter_b_id"),
                   "au": f"replay://{fid}/a", "bu": f"replay://{fid}/b", "wc": f.get("weight_class"),
                   "pos": b["FightOrder"] - 1, "oa": f.get("odds_a"), "ob": f.get("odds_b"),
                   "ia": f.get("implied_prob_a"), "ib": f.get("implied_prob_b"),
                   "start": datetime.fromisoformat(b["CardSegmentStartTime"].replace("Z", "+00:00"))})
            if f.get("win_prob_a") is not None:
                conn.execute(text("""
                    INSERT INTO upcoming_predictions (id, fight_id, model_version, win_prob_a, win_prob_b,
                        method_ko_tko, method_sub, method_dec, predicted_at, pipeline_version)
                    VALUES (:id, :f, :v, :a, :b, :ko, :sub, :dec, now(), 'replay')
                """), {"id": f"RQ{i:04d}", "f": fid, "v": f.get("model_version"), "a": f["win_prob_a"],
                       "b": f["win_prob_b"], "ko": f.get("pred_method_ko_tko"), "sub": f.get("pred_method_sub"),
                       "dec": f.get("pred_method_dec")})
    print(f"Seeded {card['event_name']} as today's card ({today}, event id {event_id}): "
          f"{len(fights)} bouts, {sum(1 for f in fights if f.get('win_prob_a') is not None)} with predictions")


def seed_recording(name: str, url: str = DEFAULT_URL) -> None:
    """A recorded night (live/replay/recording.py) as today's card, with the
    pre-fight predictions and odds the site showed for it when the fixture has
    them ({name}_predictions.json)."""
    from live.replay.recording import load, shifted

    _check_local(url)
    today = datetime.now(timezone.utc).date()
    card = shifted(load(name), today).card
    pred_file = FIXTURES / f"{name}_predictions.json"
    preds = {(p["fighter_a_name"], p["fighter_b_name"]): p
             for p in (json.loads(pred_file.read_text(encoding="utf-8"))["predictions"] if pred_file.exists() else [])}
    event_id = new_event_id()

    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
        conn.execute(text(UPCOMING_DDL))
        for migration in MIGRATIONS:
            conn.connection.cursor().execute(migration.read_text(encoding="utf-8"))
        conn.execute(text("""
            INSERT INTO upcoming_events (id, event_name, date_proper, ufcstats_url, is_numbered, scraped_at,
                                         ufc_event_fmid)
            VALUES (:id, :n, :d, :u, FALSE, now(), :f)
        """), {"id": event_id, "n": card["event"]["event_name"], "d": today, "u": f"replay://{name}",
               "f": card["event"]["ufc_event_fmid"]})
        for i, f in enumerate(card["fights"], start=1):
            fid, p = f"RP{i:04d}", preds.get((f["fighter_a_name"], f["fighter_b_name"])) or {}
            conn.execute(text("""
                INSERT INTO upcoming_fights (id, event_id, fighter_a_name, fighter_b_name, fighter_a_url,
                    fighter_b_url, weight_class, is_title_fight, is_interim_title, scraped_at, position, archived,
                    odds_a, odds_b, implied_prob_a, implied_prob_b, section_start_at)
                VALUES (:id, :e, :a, :b, :au, :bu, :wc, :t, FALSE, now(), :pos, FALSE, :oa, :ob, :ia, :ib, :start)
            """), {"id": fid, "e": event_id, "a": f["fighter_a_name"], "b": f["fighter_b_name"],
                   "au": f"replay://{fid}/a", "bu": f"replay://{fid}/b", "wc": f["weight_class"],
                   "t": f["is_title_fight"], "pos": f["position"], "oa": p.get("odds_a"), "ob": p.get("odds_b"),
                   "ia": p.get("implied_prob_a"), "ib": p.get("implied_prob_b"),
                   "start": datetime.fromisoformat(f["section_start_at"]) if f["section_start_at"] else None})
            if p.get("win_prob_a") is not None:
                conn.execute(text("""
                    INSERT INTO upcoming_predictions (id, fight_id, model_version, win_prob_a, win_prob_b,
                        method_ko_tko, method_sub, method_dec, predicted_at, pipeline_version)
                    VALUES (:id, :f, :v, :a, :b, :ko, :sub, :dec, now(), 'replay')
                """), {"id": f"RQ{i:04d}", "f": fid, "v": p["model_version"], "a": p["win_prob_a"],
                       "b": p["win_prob_b"], "ko": p["pred_method_ko_tko"], "sub": p["pred_method_sub"],
                       "dec": p["pred_method_dec"]})
    print(f"Seeded {card['event']['event_name']} ({name}) as today's card ({today}, event id {event_id}): "
          f"{len(card['fights'])} bouts, {sum(1 for f in card['fights'] if (f['fighter_a_name'], f['fighter_b_name']) in preds)} with predictions")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", default=DEFAULT_URL)
    ap.add_argument("--recording", help="seed a recorded night (e.g. dec05) as today's card instead of Nov 21")
    args = ap.parse_args()
    if args.recording:
        seed_recording(args.recording, args.database_url)
    else:
        seed(args.database_url)


if __name__ == "__main__":
    main()
