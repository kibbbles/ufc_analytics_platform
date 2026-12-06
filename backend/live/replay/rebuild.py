"""live/replay/rebuild.py - rebuild a finished event's live feeds minute by minute.

A completed UFC.com feed keeps every bout's own tracking timestamps (fight_open,
round_start, round_end, fight_over, results, fight_complete). Walking a clock
through them turns one final document back into the sequence of documents the
feed would have served during the event. The ESPN scoreboard is rebuilt from
the same timestamps, matched to each bout by fighter names.

What is observed and what is assumed:

  Observed (from real documents):
    - Final shapes: nov21_ufc_final.json and nov21_espn_final.json.
    - Pre-fight shapes: UFC.com "Upcoming" bouts with an empty Result and
      Outcome None, and ESPN STATUS_SCHEDULED, both read from the Dec 5 2026
      feeds on 2026-11-23 (PRE_* constants below).
    - When each result was recorded: the "results" and "unofficial_winner_*"
      tracking timestamps.

  PROVISIONAL (invented; the Dec 5 recording, replayed as it was in
  recording.py and tests/test_dec05_recording.py, is the real thing. These stay
  so the hand-made scenarios below have an in-progress phase to edit):
    - Every in-progress value: UFC_LIVE_STATUS, ESPN_IN_PROGRESS and the
      event-level live fields.
    - That UFC.com flips a bout to Final at its "results" timestamp and ESPN
      posts at the "unofficial_winner_*" timestamp, with no publishing lag.
    - That ESPN's play-by-play details are empty until a bout is final.

Times are shifted by whole days (shift_days) so a replay can run "today" with
the same times of day as the original event.
"""

from __future__ import annotations

import copy
import json
import unicodedata
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"

# --- observed pre-fight shapes (Dec 5 2026 feeds, read 2026-11-23) ----------
PRE_UFC_RESULT = {"Method": None, "EndingRound": None, "EndingTime": None, "EndingStrike": None,
                  "EndingTarget": None, "EndingPosition": None, "EndingSubmission": None,
                  "EndingNotes": None, "FightOfTheNight": False, "FightScores": []}
PRE_UFC_OUTCOME = {"OutcomeId": None, "Outcome": None}
PRE_ESPN_STATUS = {"clock": 0.0, "displayClock": "-", "period": 0,
                   "type": {"id": "1", "name": "STATUS_SCHEDULED", "state": "pre", "completed": False,
                            "description": "Scheduled", "detail": "Scheduled", "shortDetail": "Scheduled"}}

# --- PROVISIONAL in-progress values (Dec 5 showed "Live" and then "Over") --
UFC_LIVE_STATUS = "Live"            # PROVISIONAL: the bout status while a fight is on
UFC_EVENT_LIVE_STATUS = "Live"      # PROVISIONAL: the event status while the card is on
ESPN_IN_PROGRESS = {"id": "2", "name": "STATUS_IN_PROGRESS", "state": "in", "completed": False,
                    "description": "In Progress", "detail": "In Progress", "shortDetail": "In Progress"}  # PROVISIONAL


def ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_like(original: str, dt: datetime) -> str:
    """Format dt the way the original string was formatted (with or without seconds)."""
    if re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\dZ$", original):
        return dt.strftime("%Y-%m-%dT%H:%MZ")
    return iso(dt)


def _tokens(name: str) -> frozenset[str]:
    a = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return frozenset(re.sub(r"[^a-z ]", " ", a.lower()).split())


@dataclass
class BoutClock:
    fight_id: int
    opened: datetime | None
    result_at: datetime | None       # UFC.com "results"
    espn_post_at: datetime | None    # "unofficial_winner_*"
    completed: datetime | None
    rounds: list[tuple[datetime, int]]   # (round_start time, round number)


class Rebuild:
    """Serve the event as it stood at any moment between window_start and window_end."""

    def __init__(self, ufc_final: dict, espn_final: dict, shift_days: int = 0):
        self.ufc_final = ufc_final
        self.espn_final = espn_final
        self.shift = timedelta(days=shift_days)
        event = ufc_final["LiveEventDetail"]
        self.clocks: dict[int, BoutClock] = {}
        for f in event["FightCard"]:
            trk = f.get("FightNightTracking") or []
            first = {}
            for t in trk:
                first.setdefault(t["Type"], ts(t["Timestamp"]))
            winner = [ts(t["Timestamp"]) for t in trk if t["Type"].startswith("unofficial_winner")]
            self.clocks[f["FightId"]] = BoutClock(
                fight_id=f["FightId"],
                opened=first.get("fight_open"),
                result_at=first.get("results") or first.get("fight_complete"),
                espn_post_at=min(winner) if winner else first.get("results"),
                completed=first.get("fight_complete"),
                rounds=sorted((ts(t["Timestamp"]), t["RoundNumber"]) for t in trk if t["Type"] == "round_start"),
            )
        starts = [ts(f["CardSegmentStartTime"]) for f in event["FightCard"] if f.get("CardSegmentStartTime")]
        ends = [c.completed for c in self.clocks.values() if c.completed]
        self.first_section = min(starts)
        self.window_start = self.first_section - timedelta(minutes=15)
        self.window_end = max(ends) + timedelta(minutes=30)
        self.espn_match = self._match_espn()

    # Times inside the original documents are in original-event time; callers
    # work in shifted time. These two convert between them.
    def original(self, at: datetime) -> datetime:
        return at - self.shift

    def shifted(self, at: datetime) -> datetime:
        return at + self.shift

    @property
    def shifted_window(self) -> tuple[datetime, datetime]:
        return self.shifted(self.window_start), self.shifted(self.window_end)

    def _match_espn(self) -> dict[str, int]:
        """ESPN competition id -> UFC FightId, by fighters' last names."""
        out = {}
        bouts = self.ufc_final["LiveEventDetail"]["FightCard"]
        for e in self.espn_final.get("events", []):
            for c in e.get("competitions", []):
                names = [_tokens(x["athlete"]["displayName"]) for x in c["competitors"]]
                for f in bouts:
                    lasts = [_tokens(x["Name"]["LastName"]) for x in f["Fighters"]]
                    if all(any(last <= n for n in names) for last in lasts):
                        out[c["id"]] = f["FightId"]
                        break
        return out

    # --- UFC.com ----------------------------------------------------------
    def ufc_at(self, shifted_now: datetime) -> dict:
        now = self.original(shifted_now)
        doc = copy.deepcopy(self.ufc_final)
        event = doc["LiveEventDetail"]
        live_fight = None
        live_round = None
        for f in event["FightCard"]:
            c = self.clocks[f["FightId"]]
            f["FightNightTracking"] = [t for t in (f.get("FightNightTracking") or []) if ts(t["Timestamp"]) <= now]
            if c.result_at and now >= c.result_at:
                pass   # the final bout as recorded
            else:
                f["Result"] = copy.deepcopy(PRE_UFC_RESULT)
                for x in f["Fighters"]:
                    x["Outcome"] = copy.deepcopy(PRE_UFC_OUTCOME)
                    for bonus in ("KOOfTheNight", "PerformanceOfTheNight", "SubmissionOfTheNight"):
                        x[bonus] = False
                f["Accolades"] = []
                f["Status"] = UFC_LIVE_STATUS if (c.opened and now >= c.opened) else "Upcoming"
            if c.opened and now >= c.opened and not (c.completed and now >= c.completed):
                live_fight = f["FightId"]
                started = [n for t, n in c.rounds if t <= now]
                live_round = started[-1] if started else None
        opened = [c.opened for c in self.clocks.values() if c.opened]
        done = all(c.completed and now >= c.completed for c in self.clocks.values() if c.completed)
        if opened and now < min(opened):
            event["Status"] = "Upcoming"
        elif not done:
            event["Status"] = UFC_EVENT_LIVE_STATUS
        event["LiveFightId"] = live_fight
        event["LiveRoundNumber"] = live_round
        event["LiveRoundElapsedTime"] = None
        return self._shift_ufc(doc)

    def _shift_ufc(self, doc: dict) -> dict:
        if not self.shift:
            return doc
        e = doc["LiveEventDetail"]
        if e.get("StartTime"):
            e["StartTime"] = _iso_like(e["StartTime"], ts(e["StartTime"]) + self.shift)
        for f in e["FightCard"]:
            if f.get("CardSegmentStartTime"):
                f["CardSegmentStartTime"] = _iso_like(f["CardSegmentStartTime"], ts(f["CardSegmentStartTime"]) + self.shift)
            for t in f.get("FightNightTracking") or []:
                t["Timestamp"] = iso(ts(t["Timestamp"]) + self.shift)
        return doc

    # --- ESPN ---------------------------------------------------------------
    def espn_at(self, shifted_now: datetime) -> dict:
        now = self.original(shifted_now)
        doc = copy.deepcopy(self.espn_final)
        any_live = False
        all_post = True
        for e in doc.get("events", []):
            for c in e.get("competitions", []):
                fid = self.espn_match.get(c["id"])
                clock = self.clocks.get(fid) if fid else None
                if clock is None:
                    continue
                if clock.espn_post_at and now >= clock.espn_post_at:
                    continue   # final as recorded
                all_post = False
                for x in c["competitors"]:
                    x["winner"] = False
                c["details"] = []
                if clock.opened and now >= clock.opened:
                    any_live = True
                    started = [n for t, n in clock.rounds if t <= now]
                    c["status"] = {"clock": 0.0, "displayClock": "-", "period": started[-1] if started else 0,
                                   "type": dict(ESPN_IN_PROGRESS)}
                else:
                    c["status"] = copy.deepcopy(PRE_ESPN_STATUS)
            if not all_post:
                e["status"] = {"type": dict(ESPN_IN_PROGRESS)} if any_live else {"type": dict(PRE_ESPN_STATUS["type"])}
            if self.shift:
                for key in ("date", "endDate"):
                    if e.get(key):
                        e[key] = _iso_like(e[key], ts(e[key]) + self.shift)
                for c in e.get("competitions", []):
                    for key in ("date", "endDate", "startDate"):
                        if c.get(key):
                            c[key] = _iso_like(c[key], ts(c[key]) + self.shift)
        return doc

    def minutes(self) -> list[datetime]:
        """Every whole minute of the shifted window: the snapshot sequence."""
        start, end = self.shifted_window
        t = start.replace(second=0, microsecond=0)
        out = []
        while t <= end:
            out.append(t)
            t += timedelta(minutes=1)
        return out


def load_nov21(shift_days: int = 0) -> Rebuild:
    ufc = json.loads((FIXTURES / "nov21_ufc_final.json").read_text(encoding="utf-8"))
    espn = json.loads((FIXTURES / "nov21_espn_final.json").read_text(encoding="utf-8"))
    return Rebuild(ufc, espn, shift_days)


def main():
    """Write the minute-by-minute snapshots to a directory for inspection."""
    import argparse
    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("out_dir")
    args = ap.parse_args()
    r = load_nov21()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for t in r.minutes():
        stem = t.strftime("%Y%m%dT%H%MZ")
        (out / f"{stem}_ufc.json").write_text(json.dumps(r.ufc_at(t), ensure_ascii=False), encoding="utf-8")
        (out / f"{stem}_espn.json").write_text(json.dumps(r.espn_at(t), ensure_ascii=False), encoding="utf-8")
    print(f"wrote {len(r.minutes())} minutes x 2 sources to {out}")


if __name__ == "__main__":
    main()
