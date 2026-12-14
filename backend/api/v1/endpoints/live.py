"""api/v1/endpoints/live.py - fight-night state of one card.

Routes:
    GET /live/events/{event_id}    sections, bout statuses and provisional results

Built from upcoming_fights (our card, section start times) and the live_
tables the poller writes. Before the poller has run it still returns the card
with its section times and every bout "upcoming", so the page can show when
each section starts.

Results are provisional and carry no spoiler protection here: hiding them is
the page's job. A result held by the poller (sources disagree, or one still
waiting for ESPN) is returned as "pending", never as either version. A shown
result says whether ESPN confirmed it, and when it was corrected.

Shadow mode: with settings.live_public off (the default) the route answers 404
for every event, which the page reads as "no live results", so the site shows
the card exactly as it would without them. The poller keeps writing the live_
tables either way.

Responses are cached per event for LIVE_CACHE_SECONDS (5) so a room of
viewers polling every 10 seconds costs one set of queries per 5 seconds,
however many are watching.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.dependencies import get_db
from core.config import settings
from live import sources
from schemas.live import LiveBout, LiveEventResponse, LivePreviousResult, LiveResult, LiveSection

router = APIRouter()

PAUSED_AFTER = timedelta(minutes=3)   # no good UFC.com poll for this long: updates paused
_cache: dict[str, tuple[float, LiveEventResponse]] = {}

_HOLD_NOTES = {
    "sources_disagree": "UFC.com and ESPN disagree on the winner.",
    "awaiting_espn": "Waiting for ESPN to confirm.",
}


def _section_labels(keys_by_start: list[tuple[datetime | None, str]]) -> dict[str, str]:
    """Latest section is the main card; earlier ones are prelims, then early prelims."""
    ordered = [k for _, k in sorted(keys_by_start, key=lambda x: (x[0] is None, x[0]))]
    names = {1: ["Main card"], 2: ["Prelims", "Main card"], 3: ["Early prelims", "Prelims", "Main card"]}
    labels = names.get(len(ordered)) or [f"Section {i + 1}" for i in range(len(ordered) - 1)] + ["Main card"]
    return dict(zip(ordered, labels))


def build(db: Session, event_id: str, now: datetime) -> LiveEventResponse:
    event = db.execute(text("SELECT id, event_name FROM upcoming_events WHERE id = :e"), {"e": event_id}).mappings().first()
    if event is None:
        raise HTTPException(status_code=404, detail=f"Upcoming event '{event_id}' not found")
    ours = db.execute(text("""
        SELECT uf.id, uf.fighter_a_name, uf.fighter_b_name, uf.position, uf.section_start_at,
               (up.win_prob_a IS NOT NULL) AS has_prediction
        FROM upcoming_fights uf
        LEFT JOIN upcoming_predictions up ON up.fight_id = uf.id
        WHERE uf.event_id = :e AND (uf.archived IS NULL OR uf.archived = FALSE)
        ORDER BY uf.position ASC NULLS LAST, uf.id
    """), {"e": event_id}).mappings().all()
    live = {r["upcoming_fight_id"] or f"ufc:{r['ufc_fight_id']}": r for r in db.execute(text(
        "SELECT * FROM live_bouts WHERE upcoming_event_id = :e"), {"e": event_id}).mappings()}
    ev = db.execute(text("SELECT * FROM live_events WHERE upcoming_event_id = :e"), {"e": event_id}).mappings().first()

    state = "not_started" if ev is None else ("complete" if ev["status"] == "complete" else "live")
    paused = state == "live" and (ev["last_ufc_ok_at"] is None or now - ev["last_ufc_ok_at"] > PAUSED_AFTER)

    # Sections: UFC.com's segment names once the poller has seen them, else one per start time.
    starts: dict[str, datetime | None] = {}
    for r in live.values():
        if r["segment"]:
            starts[r["segment"]] = r["segment_start_at"]
    by_start_key: dict[datetime, str] = {}
    if not starts:
        for i, t in enumerate(sorted({o["section_start_at"] for o in ours if o["section_start_at"]})):
            starts[f"start-{i}"] = t
    for k, t in starts.items():
        if t is not None:
            by_start_key.setdefault(t, k)
    labels = _section_labels([(t, k) for k, t in starts.items()])
    sections = [LiveSection(key=k, label=labels[k], starts_at=starts[k])
                for k in sorted(starts, key=lambda k: (starts[k] is None, starts[k]), reverse=True)]

    def bout_from(name_a, name_b, row, fight_id, has_prediction, section_start) -> LiveBout:
        section = row["segment"] if row and row["segment"] else by_start_key.get(section_start)
        status, result, note, live_round, between = "upcoming", None, None, None, False
        if row:
            status = {"scheduled": "upcoming"}.get(row["status"], row["status"])
            live_round, between = row["live_round"], bool(row.get("between_rounds")) and row["live_round"] is not None
            if row["status"] == "final":
                if row["hold_reason"]:
                    status, note = "pending", _HOLD_NOTES.get(row["hold_reason"])
                else:
                    side = row["winner_side"]
                    prev = row["previous_result"] if row["corrected_at"] else None
                    previous = None
                    if prev:
                        ps = prev.get("winner_side")
                        previous = LivePreviousResult(
                            outcome=prev.get("outcome"), method=prev.get("method"),
                            end_round=prev.get("end_round"), end_time=prev.get("end_time"),
                            winner_name=name_a if ps == "a" else name_b if ps == "b" else None)
                    result = LiveResult(outcome=row["outcome"], winner_side=side,
                                        winner_name=name_a if side == "a" else name_b if side == "b" else None,
                                        method=row["method"], end_round=row["end_round"], end_time=row["end_time"],
                                        cross_checked=row["espn_agrees"] is True,
                                        corrected_at=row["corrected_at"], previous=previous)
            elif row["status"] == "off_card":
                note = "No longer on UFC.com's card: cancelled or replaced."
        if paused and status in ("upcoming", "in_progress"):
            status, live_round, between = "pending", None, False
            note = "Results pending: live updates are paused while UFC.com is unreachable."
        if fight_id is None:
            note = note or "Not on our card when we made predictions: no prediction."
        return LiveBout(upcoming_fight_id=fight_id, section=section, fighter_a_name=name_a, fighter_b_name=name_b,
                        status=status, live_round=live_round, between_rounds=between, has_prediction=has_prediction,
                        result=result, note=note)

    # Our card in our order, with UFC.com-only bouts slotted in by UFC.com's order (1 = main event).
    rows: list[tuple[float, LiveBout]] = []
    for o in ours:
        row = live.get(o["id"])
        pos = o["position"] if o["position"] is not None else (row["bout_order"] - 1 if row and row["bout_order"] else 999)
        rows.append((pos, bout_from(o["fighter_a_name"], o["fighter_b_name"], row, o["id"],
                                    o["has_prediction"], o["section_start_at"])))
    for key, row in live.items():
        if key.startswith("ufc:"):
            pos = (row["bout_order"] - 1 if row["bout_order"] else 999) + 0.5
            rows.append((pos, bout_from(row["fighter_a_name"], row["fighter_b_name"], row, None, False, None)))
    bouts = [b for _, b in sorted(rows, key=lambda x: x[0])]

    return LiveEventResponse(event_id=event_id, event_name=event["event_name"], now=now, state=state,
                             updates_paused=paused, last_polled_at=ev["last_polled_at"] if ev else None,
                             sections=sections, bouts=bouts)


@router.get("/events/{event_id}", response_model=LiveEventResponse,
            summary="Fight-night state of a card: sections, statuses, provisional results")
def live_event(event_id: str, db: Session = Depends(get_db)) -> LiveEventResponse:
    if not settings.live_public:
        raise HTTPException(status_code=404, detail="Live results are not public")
    hit = _cache.get(event_id)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    resp = build(db, event_id, sources.now_from_clock())
    _cache[event_id] = (time.monotonic() + settings.live_cache_seconds, resp)
    return resp
