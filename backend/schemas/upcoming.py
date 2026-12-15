"""schemas/upcoming.py — Upcoming events/fights request/response schemas.

DB sources: upcoming_events, upcoming_fights, upcoming_predictions
"""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict


class UpcomingFightPrediction(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    win_prob_a:    Optional[float] = None
    win_prob_b:    Optional[float] = None
    method_ko_tko: Optional[float] = None
    method_sub:    Optional[float] = None
    method_dec:    Optional[float] = None
    model_version: Optional[str]  = None
    features_json: Optional[dict[str, Any]] = None


class UpcomingFightTraits(BaseModel):
    """What a Betting Insights strategy reads about the bout, known before it:
    the same fields and meanings as a settled pick (schemas.analytics.BettingPick),
    fighter A minus fighter B for each gap. Built by analytics/bout_traits.py."""
    model_config = ConfigDict(from_attributes=False)

    is_main_event: Optional[bool] = None   # null when the card order is unknown
    age_diff_years: Optional[float] = None
    reach_diff_inches: Optional[float] = None
    height_diff_inches: Optional[float] = None
    win_streak_diff: Optional[float] = None
    # Each fighter coming in, from their UFC record before the event.
    ufc_debut_a: bool = False
    ufc_debut_b: bool = False
    layoff_days_a: Optional[int] = None  # days since their last UFC fight; null on a debut
    layoff_days_b: Optional[int] = None
    ko_loss_last_a: bool = False  # their last fight was a KO/TKO loss
    ko_loss_last_b: bool = False
    weight_move_a: Optional[int] = None  # 1 up, -1 down, 0 same division as last time; null unknown
    weight_move_b: Optional[int] = None
    # Style axis key -> [fighter A percentile, fighter B percentile] in their
    # division from fights before the event; null when unranked.
    style: Optional[dict[str, list[Optional[int]]]] = None


class UpcomingFightResponse(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    id:             str
    event_id:       str
    fighter_a_name: Optional[str]  = None
    fighter_b_name: Optional[str]  = None
    fighter_a_id:   Optional[str]  = None
    fighter_b_id:   Optional[str]  = None
    # fighter_details "LAST" by id; None for a fighter not in the DB yet.
    fighter_a_last: Optional[str]  = None
    fighter_b_last: Optional[str]  = None
    weight_class:   Optional[str]   = None
    is_title_fight:  bool            = False
    is_interim_title: bool           = False
    is_bmf:          bool            = False  # BMF belt: never a title fight
    odds_a:         Optional[int]   = None
    odds_b:         Optional[int]   = None
    implied_prob_a: Optional[float] = None
    implied_prob_b: Optional[float] = None
    prediction:     Optional[UpcomingFightPrediction] = None
    # Null when either fighter is not in the database yet (usually a debut).
    traits:         Optional[UpcomingFightTraits] = None


class UpcomingEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    id:          str
    event_name:  Optional[str]  = None
    event_date:  Optional[date] = None
    location:    Optional[str]  = None
    is_numbered: Optional[bool] = None
    fight_count: int            = 0


class UpcomingEventWithFightsResponse(UpcomingEventResponse):
    fights: list[UpcomingFightResponse] = []


class UpcomingBout(BaseModel):
    """One predicted bout, with only what the odds calculator needs."""

    id:             str
    event_id:       str
    event_name:     Optional[str]   = None
    fighter_a_name: Optional[str]   = None
    fighter_b_name: Optional[str]   = None
    fighter_a_last: Optional[str]   = None
    fighter_b_last: Optional[str]   = None
    odds_a:         Optional[int]   = None
    odds_b:         Optional[int]   = None
    win_prob_a:     float
    win_prob_b:     float


class UpcomingBoutListResponse(BaseModel):
    """Every predicted bout on every upcoming card, by event date then card order."""

    data: list[UpcomingBout]


class UpcomingEventListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    data: list[UpcomingEventResponse]


# -- Fight detail breakdown (upcoming and past fight pages) ---------------------

class StyleAxis(BaseModel):
    key:     str
    label:   str
    unit:    str
    value_a: Optional[str] = None   # display value; None when not rankable
    pct_a:   Optional[int] = None   # percentile 0-100 within the weight class
    value_b: Optional[str] = None
    pct_b:   Optional[int] = None


class StyleProfile(BaseModel):
    """Descriptive style percentiles. Not the model's inputs."""
    weight_class:       str
    population:         int   # active fighters ranked at this weight
    min_fights:         int
    active_years:       int
    fights_at_weight_a: int
    fights_at_weight_b: int
    note_a:             Optional[str] = None  # why fighter A is not ranked, if not
    note_b:             Optional[str] = None
    axes:               list[StyleAxis]


class ModelContribution(BaseModel):
    feature: str
    label:   str
    group:   str
    value:   float   # log-odds toward fighter A (negative favors B)
    imputed: bool    # input was missing and filled; contributes 0


class ModelExplanation(BaseModel):
    items:      list[ModelContribution]
    total:      float   # sum of the items, in log-odds toward fighter A
    win_prob_a: float   # the published prediction the items explain


class FightBreakdown(BaseModel):
    style:             Optional[StyleProfile] = None
    style_note:        Optional[str] = None
    explanation:       Optional[ModelExplanation] = None
    explanation_note:  Optional[str] = None
