"""schemas/live.py - GET /api/v1/live/events/{event_id}."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel

BoutStatus = Literal["upcoming", "in_progress", "final", "pending", "cancelled", "off_card"]


class LivePreviousResult(BaseModel):
    """What a corrected result said before UFC.com changed it."""
    outcome: Optional[Literal["win", "draw", "no_contest"]] = None
    winner_name: Optional[str] = None
    method: Optional[str] = None
    end_round: Optional[int] = None
    end_time: Optional[str] = None


class LiveResult(BaseModel):
    outcome: Literal["win", "draw", "no_contest"]
    winner_side: Optional[Literal["a", "b"]] = None
    winner_name: Optional[str] = None
    method: Optional[str] = None
    end_round: Optional[int] = None
    end_time: Optional[str] = None
    cross_checked: bool = False   # ESPN posted the same result; False: UFC.com only
    corrected_at: Optional[datetime] = None   # set when UFC.com changed this result after it was shown
    previous: Optional[LivePreviousResult] = None   # the result before that change; set with corrected_at


class LiveSection(BaseModel):
    key: str                      # UFC.com CardSegment ("Main", "Prelims1") or "start-N"
    label: str                    # "Main card", "Prelims", "Early prelims"
    starts_at: Optional[datetime] = None


class LiveBout(BaseModel):
    upcoming_fight_id: Optional[str] = None   # None: on UFC.com's card, not ours
    section: Optional[str] = None             # LiveSection.key
    fighter_a_name: Optional[str] = None
    fighter_b_name: Optional[str] = None
    status: BoutStatus
    live_round: Optional[int] = None         # the round under way, or the last one while between_rounds
    between_rounds: bool = False
    has_prediction: bool = False
    result: Optional[LiveResult] = None       # only for status "final"
    note: Optional[str] = None                # why a result is pending, or why a bout is off the card


class LiveEventResponse(BaseModel):
    event_id: str
    event_name: Optional[str] = None
    now: datetime
    state: Literal["not_started", "live", "complete"]
    updates_paused: bool = False              # UFC.com unreachable: unfinished bouts read "pending"
    provisional: bool = True                  # live results until the post-event scrape confirms them
    last_polled_at: Optional[datetime] = None
    sections: list[LiveSection]
    # Card order, main event first. Bouts are fought in the reverse order, so the
    # next bout to start is the last one still upcoming.
    bouts: list[LiveBout]
