"""api/v1/endpoints/upcoming.py — Upcoming event endpoints.

Routes:
    GET /upcoming/events            All upcoming events ordered by date ASC
    GET /upcoming/events/{id}       Single event + full fight card + predictions
    GET /upcoming/fights/{id}       Single fight + prediction
    GET /upcoming/fights/{id}/breakdown  Style percentiles + why the model leans
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from analytics.style_profile import style_profile
from api.dependencies import get_db
from ml.explain import explain
from ml.predictor import load_selection, predict
from schemas.upcoming import (
    ModelExplanation,
    StyleProfile,
    UpcomingEventListResponse,
    UpcomingEventResponse,
    UpcomingEventWithFightsResponse,
    UpcomingFightBreakdown,
    UpcomingFightPrediction,
    UpcomingFightResponse,
)

# The breakdown explains the published probability. The loaded model re-run on
# the stored inputs must reproduce it; if it does not, the prediction came from
# another model or other inputs and the bars would explain a number nobody is
# shown.
_REPRODUCE_TOLERANCE = 0.0005

logger = logging.getLogger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _prediction_from_row(row) -> UpcomingFightPrediction | None:
    """Build prediction schema from a DB row — returns None if no prediction exists."""
    if row is None or row["win_prob_a"] is None:
        return None
    return UpcomingFightPrediction(
        win_prob_a=row["win_prob_a"],
        win_prob_b=row["win_prob_b"],
        method_ko_tko=row["method_ko_tko"],
        method_sub=row["method_sub"],
        method_dec=row["method_dec"],
        model_version=row["model_version"],
        features_json=row["features_json"],
    )


# ---------------------------------------------------------------------------
# GET /upcoming/events
# ---------------------------------------------------------------------------

@router.get(
    "/events",
    response_model=UpcomingEventListResponse,
    summary="List all upcoming UFC events",
)
def list_upcoming_events(db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT
            ue.id,
            ue.event_name,
            ue.date_proper   AS event_date,
            ue.location,
            ue.is_numbered,
            COUNT(uf.id)     AS fight_count
        FROM upcoming_events ue
        LEFT JOIN upcoming_fights uf
            ON uf.event_id = ue.id
            AND (uf.archived IS NULL OR uf.archived = FALSE)
        WHERE ue.date_proper >= CURRENT_DATE - INTERVAL '1 day'
        GROUP BY ue.id
        ORDER BY ue.date_proper ASC
    """)).mappings().all()

    return UpcomingEventListResponse(
        data=[UpcomingEventResponse(**dict(r)) for r in rows]
    )


# ---------------------------------------------------------------------------
# GET /upcoming/events/{event_id}
# ---------------------------------------------------------------------------

@router.get(
    "/events/{event_id}",
    response_model=UpcomingEventWithFightsResponse,
    summary="Get upcoming event with full fight card",
)
def get_upcoming_event(event_id: str, db: Session = Depends(get_db)):
    event_row = db.execute(text("""
        SELECT
            ue.id,
            ue.event_name,
            ue.date_proper  AS event_date,
            ue.location,
            ue.is_numbered,
            COUNT(uf.id)    AS fight_count
        FROM upcoming_events ue
        LEFT JOIN upcoming_fights uf ON uf.event_id = ue.id
        WHERE ue.id = :event_id
        GROUP BY ue.id
    """), {"event_id": event_id}).mappings().first()

    if event_row is None:
        raise HTTPException(status_code=404, detail=f"Upcoming event '{event_id}' not found")

    fight_rows = db.execute(text("""
        SELECT
            uf.id,
            uf.event_id,
            uf.fighter_a_name,
            uf.fighter_b_name,
            uf.fighter_a_id,
            uf.fighter_b_id,
            uf.weight_class,
            uf.is_title_fight,
            uf.is_interim_title,
            uf.odds_a,
            uf.odds_b,
            uf.implied_prob_a,
            uf.implied_prob_b,
            up.win_prob_a,
            up.win_prob_b,
            up.method_ko_tko,
            up.method_sub,
            up.method_dec,
            up.model_version,
            up.features_json
        FROM upcoming_fights uf
        LEFT JOIN upcoming_predictions up ON up.fight_id = uf.id
        WHERE uf.event_id = :event_id
          AND (uf.archived IS NULL OR uf.archived = FALSE)
        ORDER BY uf.position ASC NULLS LAST, uf.id ASC
    """), {"event_id": event_id}).mappings().all()

    fights = [
        UpcomingFightResponse(
            **{k: v for k, v in dict(r).items()
               if k in UpcomingFightResponse.model_fields},
            prediction=_prediction_from_row(r),
        )
        for r in fight_rows
    ]

    return UpcomingEventWithFightsResponse(**dict(event_row), fights=fights)


# ---------------------------------------------------------------------------
# GET /upcoming/fights/{fight_id}
# ---------------------------------------------------------------------------

@router.get(
    "/fights/{fight_id}",
    response_model=UpcomingFightResponse,
    summary="Get single upcoming fight with prediction",
)
def get_upcoming_fight(fight_id: str, db: Session = Depends(get_db)):
    row = db.execute(text("""
        SELECT
            uf.id,
            uf.event_id,
            uf.fighter_a_name,
            uf.fighter_b_name,
            uf.fighter_a_id,
            uf.fighter_b_id,
            uf.weight_class,
            uf.is_title_fight,
            uf.is_interim_title,
            uf.odds_a,
            uf.odds_b,
            uf.implied_prob_a,
            uf.implied_prob_b,
            up.win_prob_a,
            up.win_prob_b,
            up.method_ko_tko,
            up.method_sub,
            up.method_dec,
            up.model_version,
            up.features_json
        FROM upcoming_fights uf
        LEFT JOIN upcoming_predictions up ON up.fight_id = uf.id
        WHERE uf.id = :fight_id
          AND (uf.archived IS NULL OR uf.archived = FALSE)
    """), {"fight_id": fight_id}).mappings().first()

    if row is None:
        raise HTTPException(status_code=404, detail=f"Upcoming fight '{fight_id}' not found")

    return UpcomingFightResponse(
        **{k: v for k, v in dict(row).items()
           if k in UpcomingFightResponse.model_fields},
        prediction=_prediction_from_row(row),
    )


# ---------------------------------------------------------------------------
# GET /upcoming/fights/{fight_id}/breakdown
# ---------------------------------------------------------------------------

def _explanation(store, row) -> tuple[ModelExplanation | None, str | None]:
    feat, stored = row["features_json"], row["win_prob_a"]
    if feat is None or stored is None:
        return None, "No prediction for this bout yet."
    if not getattr(store, "ready", False):
        return None, "The model is not loaded right now."
    sel = load_selection()
    reproduced = predict(store, feat, sel)["win_probability"]
    if abs(reproduced - stored) > _REPRODUCE_TOLERANCE:
        logger.info("breakdown: fight %s stored %.4f, loaded model gives %.4f",
                    row["id"], stored, reproduced)
        return None, ("This prediction was made by an earlier version of the model. "
                      "Its breakdown returns once the prediction is refreshed.")
    result = explain(store, feat, sel)
    if result is None:
        return None, "The deployed model is not linear, so its reasons cannot be split exactly."
    return ModelExplanation(**result, win_prob_a=stored), None


@router.get(
    "/fights/{fight_id}/breakdown",
    response_model=UpcomingFightBreakdown,
    summary="Style percentiles and the model's per-input reasons for one upcoming fight",
)
def get_upcoming_fight_breakdown(fight_id: str, request: Request, db: Session = Depends(get_db)):
    row = db.execute(text("""
        SELECT uf.id, uf.fighter_a_id, uf.fighter_b_id, uf.weight_class,
               up.win_prob_a, up.features_json
        FROM upcoming_fights uf
        LEFT JOIN upcoming_predictions up ON up.fight_id = uf.id
        WHERE uf.id = :fight_id
          AND (uf.archived IS NULL OR uf.archived = FALSE)
    """), {"fight_id": fight_id}).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Upcoming fight '{fight_id}' not found")

    explanation, explanation_note = _explanation(request.app.state.models, row)

    style, style_note = None, None
    try:
        profile = style_profile(db.connection(), row["weight_class"],
                                (row["fighter_a_id"], row["fighter_b_id"]))
    except Exception:  # descriptive extra; never take the page down with it
        logger.exception("breakdown: style profile failed for fight %s", fight_id)
        profile = None
        style_note = "The style comparison is unavailable right now."
    if profile is not None:
        style = StyleProfile(**profile)
    elif style_note is None:
        style_note = "Too few active fighters at this weight to rank."

    return UpcomingFightBreakdown(style=style, style_note=style_note,
                                  explanation=explanation, explanation_note=explanation_note)
