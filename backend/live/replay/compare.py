"""live/replay/compare.py - compare a poller run with the recording of the same night.

The shadow run on Dec 12 2026 writes live_bouts, live_bout_changes and
live_poll_log while record_live_feeds.py records the same feeds into
live_feed_snapshots. This lines the two up bout by bout (by UFC.com FightId):

  - result: the poller's final winner, method, round and time against the last
    result UFC.com served in the recording;
  - timing: when the recording first held a complete result, when the poller
    first had it, and when the poller first showed it (no hold);
  - ESPN: the winner ESPN flagged in the recording against the one the poller
    recorded;
  - anything the poller corrected or held, and gaps or failures in its polling;
  - the ESPN hold, per bout: when the result was first held, when it would
    have shown without the hold (the poller first had it), when it was
    actually shown, every hold reason seen, and whether ESPN ever disagreed
    on the winner.

It only reads. Run from backend/:
    python -m live.replay.compare --event PV7G94 --recording ufc-1349                # Dec 12, public schema
    python -m live.replay.compare --event E2E05 --fixture dec05 --schema live_e2e    # the deployed test
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import text

from live import sources
from live.db import SCHEMA_RE
from live.replay import recording as recorded


@dataclass
class Truth:
    fight_id: int
    name_a: str
    name_b: str
    first_complete_at: datetime | None = None
    first_final_at: datetime | None = None
    result: tuple | None = None            # (winner name or outcome, method, round, time), last seen
    results_seen: list = field(default_factory=list)
    espn_winner: str | None = None         # winner's name per ESPN, last seen
    espn_first_at: datetime | None = None


def _ufc_result(f: dict) -> tuple | None:
    outs = [(x.get("Outcome") or {}).get("Outcome") for x in f["Fighters"]]
    res = f.get("Result") or {}
    if not (all(o in sources.UFC_OUTCOMES for o in outs) and res.get("Method")):
        return None
    names = [f"{x['Name'].get('FirstName') or ''} {x['Name'].get('LastName') or ''}".strip() for x in f["Fighters"]]
    who = next((n for n, o in zip(names, outs) if o == "Win"), outs[0])
    return (who, res.get("Method"), res.get("EndingRound"), res.get("EndingTime"))


def truth_from(rec: recorded.Recording) -> dict[int, Truth]:
    out: dict[int, Truth] = {}
    for r in rec.ufc:
        if r.http_status != 200:
            continue
        for f in json.loads(r.body)["LiveEventDetail"]["FightCard"]:
            if len(f.get("Fighters") or []) != 2:
                continue
            names = [f"{x['Name'].get('FirstName') or ''} {x['Name'].get('LastName') or ''}".strip()
                     for x in f["Fighters"]]
            t = out.setdefault(int(f["FightId"]), Truth(int(f["FightId"]), *names))
            res = _ufc_result(f)
            if res:
                t.first_complete_at = t.first_complete_at or r.at
                if not t.results_seen or t.results_seen[-1][1] != res:
                    t.results_seen.append((r.at, res))
                t.result = res
            if f.get("Status") == "Final" and t.first_final_at is None:
                t.first_final_at = r.at
    for r in rec.espn:
        if r.http_status != 200:
            continue
        try:
            bouts = sources.parse_espn(json.loads(r.body))
        except ValueError:
            continue
        for e in bouts:
            if not e.posted or e.winner_a == e.winner_b:
                continue
            for t in out.values():
                if sources.orientation(t.name_a, t.name_b, e.name_a, e.name_b):
                    t.espn_winner = e.name_a if e.winner_a else e.name_b
                    t.espn_first_at = t.espn_first_at or r.at
    return out


@dataclass
class Hold:
    had_at: datetime | None = None         # first poll with a final result: shown then without the hold
    held_at: datetime | None = None        # first poll the result was held
    shown_at: datetime | None = None       # first poll it was shown
    reasons: list = field(default_factory=list)   # hold reasons, in the order first seen
    espn_other_winner: bool = False        # ESPN named the other fighter as winner at some poll
    espn_no_winner: bool = False           # ESPN posted the bout over with no winner while UFC.com had one

    @property
    def espn_disagreed(self) -> bool:
        return self.espn_other_winner or self.espn_no_winner


def holds_from(changes) -> dict:
    """{ufc_fight_id: Hold}, replaying live_bout_changes rows ({changed_at, ufc_fight_id, changes}) in order."""
    state: dict = {}
    out: dict = {}
    for c in changes:
        fid = c["ufc_fight_id"]
        s = state.setdefault(fid, {})
        for k, (_, new) in c["changes"].items():
            s[k] = new
        h = out.setdefault(fid, Hold())
        t = c["changed_at"]
        final = s.get("status") == "final" and s.get("outcome") is not None
        if final:
            h.had_at = h.had_at or t
            if s.get("hold_reason"):
                h.held_at = h.held_at or t
            else:
                h.shown_at = h.shown_at or t
        if s.get("hold_reason") and s["hold_reason"] not in h.reasons:
            h.reasons.append(s["hold_reason"])
        if final and s.get("outcome") == "win" and s.get("espn_winner_side") in ("a", "b")                 and s["espn_winner_side"] != s.get("winner_side"):
            h.espn_other_winner = True
        if final and s.get("outcome") == "win" and s.get("espn_winner_side") == "none":
            h.espn_no_winner = True
    return out


def _hhmm(t: datetime | None) -> str:
    return f"{t:%H:%M:%S}" if t else "-"


def _same(x: str | None, y: str | None) -> bool:
    if not x or not y:
        return x == y
    return bool(sources.tokens(x) <= sources.tokens(y) or sources.tokens(y) <= sources.tokens(x))


def _m(a: datetime | None, b: datetime | None) -> str:
    if a is None or b is None:
        return "-"
    return f"{(a - b).total_seconds() / 60:+.1f}"


def compare(event_id: str, rec: recorded.Recording, schema: str, gap_minutes: float) -> int:
    from db.database import engine

    if not SCHEMA_RE.match(schema):
        raise SystemExit(f"bad schema {schema!r}")
    truth = truth_from(rec)
    with engine.connect() as conn:
        conn.execute(text(f"SET search_path TO {schema}"))
        bouts = conn.execute(text("SELECT * FROM live_bouts WHERE upcoming_event_id = :e ORDER BY bout_order"),
                             {"e": event_id}).mappings().all()
        changes = conn.execute(text("""
            SELECT changed_at, ufc_fight_id, changes FROM live_bout_changes
            WHERE upcoming_event_id = :e ORDER BY changed_at, id
        """), {"e": event_id}).mappings().all()
        polls = conn.execute(text("""
            SELECT polled_at, ok, ufc_http, espn_http, errors FROM live_poll_log
            WHERE upcoming_event_id = :e ORDER BY polled_at
        """), {"e": event_id}).mappings().all()

    holds = holds_from(changes)
    shown_at = {fid: h.shown_at for fid, h in holds.items() if h.shown_at}

    problems = 0
    print(f"{'bout':44} {'result':6} {'ESPN':5} {'had':>6} {'shown':>6} {'vs Final':>8}  notes")
    print(f"{'':44} {'':6} {'':5} {'(min after the recording first had the result)':>30}")
    for b in bouts:
        label = f"{b['fighter_a_name']} vs {b['fighter_b_name']}"[:44]
        t = truth.get(b["ufc_fight_id"])
        notes = []
        if t is None:
            print(f"{label:44} not in the recording ({b['status']})")
            problems += 1
            continue
        winner = (b["fighter_a_name"] if b["winner_side"] == "a" else b["fighter_b_name"]
                  if b["winner_side"] == "b" else b["outcome"])
        ours = (winner, b["method"], b["end_round"], b["end_time"])
        ok = t.result is not None and _same(ours[0], t.result[0]) and ours[1:] == tuple(t.result[1:])
        espn_ours = (b["fighter_a_name"] if b["espn_winner_side"] == "a" else b["fighter_b_name"]
                     if b["espn_winner_side"] == "b" else None)
        espn_ok = _same(espn_ours, t.espn_winner)
        if not ok:
            notes.append(f"poller {ours} vs recording {t.result}")
        if not espn_ok:
            notes.append(f"ESPN poller {espn_ours} vs recording {t.espn_winner}")
        if len(t.results_seen) > 1:
            notes.append(f"UFC.com changed its result {len(t.results_seen) - 1}x in the recording")
        if b["corrected_at"]:
            notes.append(f"corrected at {b['corrected_at']:%H:%M}Z from {b['previous_result']}")
        if b["hold_reason"]:
            notes.append(f"still held: {b['hold_reason']}")
        problems += (not ok) + (not espn_ok)
        print(f"{label:44} {'match' if ok else 'DIFF':6} {'match' if espn_ok else 'DIFF':5} "
              f"{_m(b['result_first_seen_at'], t.first_complete_at):>6} "
              f"{_m(shown_at.get(b['ufc_fight_id']), t.first_complete_at):>6} "
              f"{_m(shown_at.get(b['ufc_fight_id']), t.first_final_at):>8}  {'; '.join(notes)}")
    missing = set(truth) - {b["ufc_fight_id"] for b in bouts}
    for fid in missing:
        t = truth[fid]
        print(f"{t.name_a + ' vs ' + t.name_b:44} in the recording, not written by the poller")
        problems += 1

    print("\nESPN hold (UTC; 'cost' is minutes from when the poller had the result to when it showed it)")
    print(f"{'bout':44} {'held':>8} {'unheld':>8} {'shown':>8} {'cost':>5}  {'reasons':28} ESPN")
    for b in bouts:
        h = holds.get(b["ufc_fight_id"], Hold())
        cost = f"{(h.shown_at - h.had_at).total_seconds() / 60:.1f}" if h.shown_at and h.had_at else "-"
        label = f"{b['fighter_a_name']} vs {b['fighter_b_name']}"[:44]
        print(f"{label:44} {_hhmm(h.held_at):>8} {_hhmm(h.had_at):>8} {_hhmm(h.shown_at):>8} {cost:>5}  "
              f"{', '.join(h.reasons) or '-':28} "
              f"{'OTHER WINNER' if h.espn_other_winner else 'posted, no winner' if h.espn_no_winner else 'agreed'}")
    held = [h for h in holds.values() if h.held_at]
    costs = [(h.shown_at - h.had_at).total_seconds() / 60 for h in holds.values() if h.shown_at and h.had_at]
    print(f"{len(held)} of {len(bouts)} bouts held at least once; "
          f"ESPN named another winner on {sum(1 for h in holds.values() if h.espn_other_winner)}, "
          f"posted with no winner on {sum(1 for h in holds.values() if h.espn_no_winner)}; "
          f"total delay {sum(costs):.1f} min, longest {max(costs, default=0):.1f} min")

    gaps = [(a["polled_at"], b["polled_at"]) for a, b in zip(polls, polls[1:])
            if (b["polled_at"] - a["polled_at"]).total_seconds() > gap_minutes * 60]
    failed = [p for p in polls if not p["ok"]]
    print(f"\npolls: {len(polls)}, {len(polls) - len(failed)} ok, "
          f"{polls[0]['polled_at']:%H:%M}Z to {polls[-1]['polled_at']:%H:%M}Z" if polls else "\npolls: none")
    for p in failed:
        print(f"  failed {p['polled_at']:%H:%M}Z ufc {p['ufc_http']} espn {p['espn_http']}: "
              f"{'; '.join((p['errors'] or {}).get('errors', []))}")
    for a, b in gaps:
        print(f"  gap {a:%H:%M}Z to {b:%H:%M}Z ({(b - a).total_seconds() / 60:.1f} min)")
    print(f"\n{len(bouts)} bouts written, {len(truth)} in the recording, {problems} difference(s)")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--event", required=True, help="upcoming_events.id the poller wrote under")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--recording", help="live_feed_snapshots.recording, e.g. ufc-1349")
    src.add_argument("--fixture", help="a recording fixture, e.g. dec05")
    ap.add_argument("--schema", default="public")
    ap.add_argument("--gap-minutes", type=float, default=2.0, help="report polls further apart than this")
    args = ap.parse_args()
    rec = recorded.load(args.fixture) if args.fixture else recorded.load_from_db(args.recording)
    raise SystemExit(1 if compare(args.event, rec, args.schema, args.gap_minutes) else 0)


if __name__ == "__main__":
    main()
