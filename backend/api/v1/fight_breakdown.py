"""api/v1/fight_breakdown.py - The fight page breakdown, for upcoming and past fights.

Two parts, each optional with a note saying why it is missing:
- style: percentiles from analytics.style_profile, using only fights before
  as_of (today for an upcoming fight, the bout date for a past one).
- explanation: the model's reasons as stored with the prediction when it was
  made (migration 015), never recomputed with whatever model is deployed now.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from sqlalchemy.engine import Connection

from analytics.style_profile import style_profile
from schemas.upcoming import FightBreakdown, ModelExplanation, StyleProfile

logger = logging.getLogger(__name__)

EXPLANATION_NOTES = {
    None: "The model's reasons for this prediction have not been computed yet.",
    "nonlinear_model": ("This prediction was made by a model that is not linear, "
                        "so its reasons cannot be split into exact parts."),
    "model_ambiguous": ("More than one past version of the model gives this exact probability, "
                        "and the record does not say which one made the pick."),
    "model_not_found": "The model version that made this prediction is no longer available.",
}


def _explanation(pred: dict[str, Any] | None) -> tuple[ModelExplanation | None, str | None]:
    if pred is None or pred.get("win_prob_a") is None:
        return None, "No prediction for this bout."
    if pred.get("features_json") is None:
        return None, "No model inputs were stored with this prediction."
    status, stored = pred.get("explanation_status"), pred.get("explanation_json")
    if status == "exact" and stored:
        return ModelExplanation(items=stored["items"], total=stored["total"],
                                win_prob_a=pred["win_prob_a"]), None
    return None, EXPLANATION_NOTES.get(status, EXPLANATION_NOTES[None])


def build_breakdown(conn: Connection, *, weight_class: str | None,
                    fighter_ids: tuple[str | None, str | None], as_of: date | None,
                    pred: dict[str, Any] | None, fight_ref: str) -> FightBreakdown:
    """pred: the prediction row (win_prob_a, features_json, explanation_json,
    explanation_status), or None when the bout has none."""
    explanation, explanation_note = _explanation(pred)

    style, style_note = None, None
    try:
        profile = style_profile(conn, weight_class, fighter_ids, as_of=as_of)
    except Exception:  # descriptive extra; never take the page down with it
        logger.exception("breakdown: style profile failed for %s", fight_ref)
        profile = None
        style_note = "The style comparison is unavailable right now."
    if profile is not None:
        style = StyleProfile(**profile)
    elif style_note is None:
        style_note = "Too few active fighters at this weight to rank."

    return FightBreakdown(style=style, style_note=style_note,
                          explanation=explanation, explanation_note=explanation_note)
