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


class UpcomingFightResponse(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    id:             str
    event_id:       str
    fighter_a_name: Optional[str]  = None
    fighter_b_name: Optional[str]  = None
    fighter_a_id:   Optional[str]  = None
    fighter_b_id:   Optional[str]  = None
    weight_class:   Optional[str]   = None
    is_title_fight:  bool            = False
    is_interim_title: bool           = False
    odds_a:         Optional[int]   = None
    odds_b:         Optional[int]   = None
    implied_prob_a: Optional[float] = None
    implied_prob_b: Optional[float] = None
    prediction:     Optional[UpcomingFightPrediction] = None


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
