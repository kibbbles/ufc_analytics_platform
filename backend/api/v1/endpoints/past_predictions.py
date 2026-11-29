"""api/v1/endpoints/past_predictions.py — Model scorecard endpoint.

Routes:
    GET /past-predictions                          Summary stats + recent predictions list
    GET /past-predictions/events                   Paginated event list with accuracy per event
    GET /past-predictions/events/{event_id}        All fight predictions for a given event
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

_METRICS_PATH = Path(__file__).parent.parent.parent.parent / "models" / "metrics.json"


def _test_date_from() -> str:
    """Return the test-set start date from the latest model metrics, or empty string."""
    try:
        m = json.loads(_METRICS_PATH.read_text())
        return m["test_date_range"][0]
    except Exception:
        return ""


_MODEL_LABELS = {
    "logistic_regression": "Logistic Regression",
    "random_forest":       "Random Forest",
    "xgboost":             "Gradient Boosting (XGBoost)",
}


def _best_model() -> str:
    """Human-readable name of the deployed win/loss model. Training pins it
    (DEPLOYED_MODEL in ml/train.py) rather than auto-selecting, but it is read
    live from metrics.json so the UI never hardcodes an algorithm and follows a
    re-pin with no frontend change."""
    try:
        raw = json.loads(_METRICS_PATH.read_text()).get("best_model", "")
        return _MODEL_LABELS.get(raw, raw.replace("_", " ").title() if raw else "")
    except Exception:
        return ""


def _test_ece() -> float | None:
    """Held-out test-set expected calibration error of the deployed model, or
    None when metrics.json predates training recording it."""
    try:
        ece = json.loads(_METRICS_PATH.read_text()).get("win_ece")
        return float(ece) if ece is not None else None
    except Exception:
        return None


def _n_features(request: Request) -> int:
    """Input column count of the loaded win/loss model, or 0 when none is loaded.

    Read from the fitted pipeline itself rather than selected_features.json:
    feature selection reruns weekly and the count drifts (27-30 so far), and the
    selection file can run ahead of the model if a retrain fails, while the
    pipeline is exactly what is serving predictions."""
    store    = getattr(request.app.state, "models", None)
    pipeline = getattr(store, "win_pipeline", None)
    return len(getattr(pipeline, "feature_names_in_", []))

from api.dependencies import get_db
from api.v1.fight_breakdown import build_breakdown
from schemas.past_prediction import (
    PastPredictionItem,
    PastPredictionSummary,
    PastPredictionsResponse,
    PastPredictionEventItem,
    PastPredictionEventsResponse,
    PastPredictionEventDetail,
    PastPredictionFightsResponse,
    ConfBucket,
    WeightClassStat,
    ModalStatsSection,
    PastPredictionModalStats,
    VegasComparison,
    VegasBucketStat,
    CalibrationBin,
)
from schemas.upcoming import FightBreakdown

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "",
    response_model=PastPredictionsResponse,
    summary="Model scorecard — summary accuracy + recent prediction outcomes",
)
def get_past_predictions(
    request: Request,
    limit: int = Query(default=20, ge=1, le=200, description="Number of recent predictions to return"),
    db: Session = Depends(get_db),
) -> PastPredictionsResponse:
    # ---- Summary row (test-set only: event_date >= model test start) -------
    test_from = _test_date_from()   # e.g. "2023-12-16" from metrics.json
    summary_row = db.execute(text("""
        WITH best AS (
            SELECT DISTINCT ON (fight_id) *
            FROM scored_predictions
            WHERE (:test_from = '' OR event_date >= CAST(:test_from AS date))
            ORDER BY fight_id,
                     CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
        )
        SELECT
            COUNT(*) FILTER (WHERE is_correct IS NOT NULL)                    AS total_fights,
            SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)                      AS correct,
            SUM(CASE WHEN confidence >= 0.30 THEN 1 ELSE 0 END)              AS high_conf_fights,
            SUM(CASE WHEN is_correct AND confidence >= 0.30 THEN 1 ELSE 0 END) AS high_conf_correct,
            AVG(confidence) FILTER (WHERE is_correct IS NOT NULL)             AS avg_confidence,
            MAX(event_date)                                                   AS date_to
        FROM best
    """), {"test_from": test_from}).mappings().first()

    total_fights     = int(summary_row["total_fights"] or 0)
    correct          = int(summary_row["correct"] or 0)
    high_conf_fights = int(summary_row["high_conf_fights"] or 0)
    high_conf_correct= int(summary_row["high_conf_correct"] or 0)
    avg_confidence   = float(summary_row["avg_confidence"] or 0.0)

    accuracy          = correct / total_fights if total_fights > 0 else 0.0
    high_conf_accuracy= high_conf_correct / high_conf_fights if high_conf_fights > 0 else 0.0

    date_from_val = test_from
    date_to_val   = summary_row["date_to"]

    years_rows = db.execute(text("""
        SELECT DISTINCT EXTRACT(YEAR FROM event_date)::int AS yr
        FROM scored_predictions
        WHERE event_date IS NOT NULL
          AND (:test_from = '' OR event_date >= CAST(:test_from AS date))
        ORDER BY yr DESC
    """), {"test_from": test_from}).scalars().all()

    # ---- Pre-fight only stats (test-set window, prediction_source = 'pre_fight_archive') --
    pf_row = db.execute(text("""
        SELECT
            COUNT(*)                                                            AS total,
            SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)                        AS correct,
            AVG(confidence)                                                     AS avg_confidence,
            SUM(CASE WHEN confidence >= 0.30 THEN 1 ELSE 0 END)               AS high_conf_fights,
            SUM(CASE WHEN is_correct AND confidence >= 0.30 THEN 1 ELSE 0 END) AS high_conf_correct,
            -- pipeline_version was introduced with the July 2026 streak and
            -- win_rate_diff fixes, so NULL marks a prediction made before them.
            SUM(CASE WHEN pipeline_version IS NULL THEN 1 ELSE 0 END)          AS legacy_total,
            SUM(CASE WHEN pipeline_version IS NOT NULL THEN 1 ELSE 0 END)      AS corrected_total,
            SUM(CASE WHEN pipeline_version IS NOT NULL AND is_correct THEN 1 ELSE 0 END) AS corrected_correct
        FROM scored_predictions
        WHERE prediction_source = 'pre_fight_archive'
          AND is_correct IS NOT NULL
          AND (:test_from = '' OR event_date >= CAST(:test_from AS date))
    """), {"test_from": test_from}).mappings().first()

    pf_total          = int(pf_row["total"] or 0)
    pf_correct        = int(pf_row["correct"] or 0)
    pf_avg_conf       = float(pf_row["avg_confidence"] or 0.0)
    pf_hc_fights      = int(pf_row["high_conf_fights"] or 0)
    pf_hc_correct     = int(pf_row["high_conf_correct"] or 0)
    pf_accuracy       = pf_correct / pf_total if pf_total > 0 else 0.0
    pf_hc_accuracy    = pf_hc_correct / pf_hc_fights if pf_hc_fights > 0 else 0.0
    pf_legacy_total   = int(pf_row["legacy_total"] or 0)
    pf_fixed_total    = int(pf_row["corrected_total"] or 0)
    pf_fixed_correct  = int(pf_row["corrected_correct"] or 0)
    pf_fixed_accuracy = pf_fixed_correct / pf_fixed_total if pf_fixed_total > 0 else 0.0

    # ---- Backtested only (prediction_source = 'backfill') — corrected model --
    # reconstructed over past fights.  Kept strictly separate from the live
    # track record above; the two measure different things and are never blended.
    bt_row = db.execute(text("""
        SELECT
            COUNT(*)                                                            AS total,
            SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)                        AS correct,
            AVG(confidence)                                                     AS avg_confidence,
            SUM(CASE WHEN confidence >= 0.30 THEN 1 ELSE 0 END)               AS high_conf_fights,
            SUM(CASE WHEN is_correct AND confidence >= 0.30 THEN 1 ELSE 0 END) AS high_conf_correct
        FROM scored_predictions
        WHERE prediction_source = 'backfill'
          AND is_correct IS NOT NULL
          AND (:test_from = '' OR event_date >= CAST(:test_from AS date))
    """), {"test_from": test_from}).mappings().first()

    bt_total       = int(bt_row["total"] or 0)
    bt_correct     = int(bt_row["correct"] or 0)
    bt_avg_conf    = float(bt_row["avg_confidence"] or 0.0)
    bt_hc_fights   = int(bt_row["high_conf_fights"] or 0)
    bt_hc_correct  = int(bt_row["high_conf_correct"] or 0)
    bt_accuracy    = bt_correct / bt_total if bt_total > 0 else 0.0
    bt_hc_accuracy = bt_hc_correct / bt_hc_fights if bt_hc_fights > 0 else 0.0

    # ---- Live vs Vegas baseline (pre_fight_archive fights with odds) --------
    # The "versus what baseline" context.  A fight predictor is only interesting
    # if it beats always-pick-the-favorite; surface that on the headline, not
    # buried in a modal.
    base_row = db.execute(text("""
        SELECT
            COUNT(*) AS sample,
            SUM(CASE WHEN (implied_prob_a > 0.5 AND actual_winner_id = fighter_a_id)
                       OR (implied_prob_a <= 0.5 AND actual_winner_id != fighter_a_id)
                     THEN 1 ELSE 0 END) AS vegas_correct,
            SUM(CASE WHEN (win_prob_a >= 0.5 AND actual_winner_id = fighter_a_id)
                       OR (win_prob_a < 0.5 AND actual_winner_id != fighter_a_id)
                     THEN 1 ELSE 0 END) AS model_correct,
            SUM(CASE WHEN (win_prob_a >= 0.5) != (implied_prob_a > 0.5)
                     THEN 1 ELSE 0 END) AS disagree_count,
            SUM(CASE WHEN (win_prob_a >= 0.5) != (implied_prob_a > 0.5)
                       AND ((win_prob_a >= 0.5 AND actual_winner_id = fighter_a_id)
                            OR (win_prob_a < 0.5 AND actual_winner_id != fighter_a_id))
                     THEN 1 ELSE 0 END) AS disagree_correct
        FROM scored_predictions
        WHERE prediction_source = 'pre_fight_archive'
          AND implied_prob_a IS NOT NULL
          AND actual_winner_id IS NOT NULL
          AND win_prob_a IS NOT NULL
          AND (:test_from = '' OR event_date >= CAST(:test_from AS date))
    """), {"test_from": test_from}).mappings().first()

    base_sample    = int(base_row["sample"] or 0)
    base_vegas_acc = int(base_row["vegas_correct"] or 0) / base_sample if base_sample else 0.0
    base_model_acc = int(base_row["model_correct"] or 0) / base_sample if base_sample else 0.0
    base_dis       = int(base_row["disagree_count"] or 0)
    base_dis_acc   = (int(base_row["disagree_correct"] or 0) / base_dis) if base_dis > 0 else None

    # ---- Live method pick vs always-Decision --------------------------------
    # The method pick is the argmax of the three method probabilities, frozen
    # with the winner pick. Its only honest comparator is always guessing
    # Decision, the most common outcome. actual_method is the raw UFCStats
    # string ("Decision - Split", "TKO - Doctor's Stoppage"), so it is bucketed
    # here. A DQ or overturned result matches no pick and still counts.
    method_row = db.execute(text("""
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN (predicted_method = 'Decision'   AND actual_method LIKE 'Decision%')
                       OR (predicted_method = 'KO/TKO'     AND (actual_method = 'KO/TKO' OR actual_method LIKE 'TKO%'))
                       OR (predicted_method = 'Submission' AND actual_method = 'Submission')
                     THEN 1 ELSE 0 END) AS model_correct,
            SUM(CASE WHEN actual_method LIKE 'Decision%' THEN 1 ELSE 0 END) AS decision_count
        FROM scored_predictions
        WHERE prediction_source = 'pre_fight_archive'
          AND is_correct IS NOT NULL
          AND predicted_method IS NOT NULL
          AND actual_method IS NOT NULL
          AND (:test_from = '' OR event_date >= CAST(:test_from AS date))
    """), {"test_from": test_from}).mappings().first()

    method_total = int(method_row["total"] or 0)

    summary = PastPredictionSummary(
        total_fights=total_fights,
        correct=correct,
        accuracy=accuracy,
        model_name=_best_model(),
        n_features=_n_features(request),
        test_ece=_test_ece(),
        avg_confidence=avg_confidence,
        high_conf_fights=high_conf_fights,
        high_conf_correct=high_conf_correct,
        high_conf_accuracy=high_conf_accuracy,
        date_from=date_from_val,
        date_to=str(date_to_val) if date_to_val else "",
        available_years=[int(y) for y in years_rows],
        pre_fight_total=pf_total,
        pre_fight_legacy_total=pf_legacy_total,
        pre_fight_corrected_total=pf_fixed_total,
        pre_fight_corrected_correct=pf_fixed_correct,
        pre_fight_corrected_accuracy=pf_fixed_accuracy,
        pre_fight_correct=pf_correct,
        pre_fight_accuracy=pf_accuracy,
        pre_fight_avg_confidence=pf_avg_conf,
        pre_fight_high_conf_fights=pf_hc_fights,
        pre_fight_high_conf_correct=pf_hc_correct,
        pre_fight_high_conf_accuracy=pf_hc_accuracy,
        backtest_total=bt_total,
        backtest_correct=bt_correct,
        backtest_accuracy=bt_accuracy,
        backtest_avg_confidence=bt_avg_conf,
        backtest_high_conf_fights=bt_hc_fights,
        backtest_high_conf_correct=bt_hc_correct,
        backtest_high_conf_accuracy=bt_hc_accuracy,
        baseline_sample=base_sample,
        baseline_vegas_accuracy=base_vegas_acc,
        baseline_model_accuracy=base_model_acc,
        baseline_disagree_count=base_dis,
        baseline_disagree_accuracy=base_dis_acc,
        baseline_vegas_correct=int(base_row["vegas_correct"] or 0),
        baseline_model_correct=int(base_row["model_correct"] or 0),
        method_total=method_total,
        method_correct=int(method_row["model_correct"] or 0),
        method_decision_count=int(method_row["decision_count"] or 0),
    )

    # ---- Recent predictions -------------------------------------------------
    if total_fights == 0:
        return PastPredictionsResponse(summary=summary, recent=[])

    recent_rows = db.execute(text("""
        WITH best AS (
            SELECT DISTINCT ON (fight_id)
                fight_id, event_id, event_name, event_date,
                fighter_a_id, fighter_b_id, fighter_a_name, fighter_b_name,
                weight_class, win_prob_a, win_prob_b,
                pred_method_ko_tko, pred_method_sub, pred_method_dec,
                predicted_winner_id, predicted_method,
                actual_winner_id, actual_method,
                is_correct, confidence, is_upset,
                prediction_source, pre_fight_predicted_at,
                (SELECT fr.is_title_fight  FROM fight_results fr WHERE fr.fight_id = scored_predictions.fight_id LIMIT 1) AS is_title_fight,
                (SELECT fr.is_interim_title FROM fight_results fr WHERE fr.fight_id = scored_predictions.fight_id LIMIT 1) AS is_interim_title
            FROM scored_predictions
            ORDER BY fight_id,
                     CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
        )
        SELECT best.*
        FROM best
        LEFT JOIN fight_details fd ON fd.id = best.fight_id
        LEFT JOIN LATERAL (
            SELECT uf.position FROM upcoming_fights uf
            WHERE (uf.fighter_a_id = best.fighter_a_id AND uf.fighter_b_id = best.fighter_b_id)
               OR (uf.fighter_a_id = best.fighter_b_id AND uf.fighter_b_id = best.fighter_a_id)
            ORDER BY uf.scraped_at DESC LIMIT 1
        ) uf_pos ON TRUE
        ORDER BY event_date DESC, COALESCE(fd.position, uf_pos.position, 999) ASC
        LIMIT :limit
    """), {"limit": limit}).mappings().all()

    recent = [PastPredictionItem(**dict(r)) for r in recent_rows]

    return PastPredictionsResponse(summary=summary, recent=recent)


@router.get(
    "/events",
    response_model=PastPredictionEventsResponse,
    summary="Paginated list of events that have model predictions, most recent first",
)
def list_past_prediction_events(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    search: str | None = Query(None),
    year: int | None = Query(None),
    db: Session = Depends(get_db),
) -> PastPredictionEventsResponse:
    params: dict = {}
    conditions: list[str] = []

    if search:
        conditions.append("LOWER(event_name) LIKE LOWER(:search)")
        params["search"] = f"%{search}%"
    if year:
        conditions.append("EXTRACT(YEAR FROM event_date) = :year")
        params["year"] = year

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    total: int = db.execute(text(f"""
        WITH best AS (
            SELECT DISTINCT ON (fight_id) *
            FROM scored_predictions
            ORDER BY fight_id,
                     CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
        )
        SELECT COUNT(DISTINCT event_id)
        FROM best
        {where}
    """), params).scalar() or 0

    params["limit"]  = page_size
    params["offset"] = (page - 1) * page_size

    rows = db.execute(text(f"""
        WITH best AS (
            SELECT DISTINCT ON (fight_id) *
            FROM scored_predictions
            ORDER BY fight_id,
                     CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
        )
        SELECT
            event_id,
            MAX(event_name)   AS event_name,
            MAX(event_date)   AS event_date,
            COUNT(*) FILTER (WHERE is_correct IS NOT NULL) AS fight_count,
            SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)  AS correct_count
        FROM best
        {where}
        GROUP BY event_id
        ORDER BY MAX(event_date) DESC
        LIMIT :limit OFFSET :offset
    """), params).mappings().all()

    items = [
        PastPredictionEventItem(
            event_id=r["event_id"],
            event_name=r["event_name"],
            event_date=r["event_date"],
            fight_count=int(r["fight_count"]),
            correct_count=int(r["correct_count"]),
            accuracy=int(r["correct_count"]) / int(r["fight_count"]) if r["fight_count"] else 0.0,
        )
        for r in rows
    ]

    return PastPredictionEventsResponse(
        data=items,
        total=total,
        total_pages=math.ceil(total / page_size) if total else 0,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/events/{event_id}",
    response_model=PastPredictionEventDetail,
    summary="All model predictions for a specific past event",
)
def get_past_prediction_event(
    event_id: str,
    db: Session = Depends(get_db),
) -> PastPredictionEventDetail:
    rows = db.execute(text("""
        -- Fights whose live prediction was written after their card section
        -- began (migration 011). They stay on the card with their result, but
        -- every prediction field is null, and they replace any other
        -- prediction for the fight, so no substitute pick is shown in their place.
        WITH late AS (
            SELECT fight_id
            FROM past_predictions
            WHERE event_id = :event_id
              AND prediction_source = 'pre_fight_archive'
              AND prediction_after_start
        ),
        best AS (
            SELECT DISTINCT ON (fight_id)
                fight_id, event_id, event_name, event_date,
                fighter_a_id, fighter_b_id, fighter_a_name, fighter_b_name,
                weight_class, win_prob_a, win_prob_b,
                pred_method_ko_tko, pred_method_sub, pred_method_dec,
                predicted_winner_id, predicted_method,
                actual_winner_id, actual_method,
                is_correct, confidence, is_upset,
                prediction_source, pre_fight_predicted_at,
                NULL::text AS not_scored_reason
            FROM scored_predictions
            WHERE event_id = :event_id
              AND fight_id NOT IN (SELECT fight_id FROM late)
            ORDER BY fight_id,
                     CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
        ),
        not_scored AS (
            SELECT
                fight_id, event_id, event_name, event_date,
                fighter_a_id, fighter_b_id, fighter_a_name, fighter_b_name,
                weight_class,
                NULL::float AS win_prob_a, NULL::float AS win_prob_b,
                NULL::float AS pred_method_ko_tko, NULL::float AS pred_method_sub,
                NULL::float AS pred_method_dec,
                NULL::text AS predicted_winner_id, NULL::text AS predicted_method,
                actual_winner_id, actual_method,
                NULL::boolean AS is_correct, NULL::float AS confidence, NULL::boolean AS is_upset,
                prediction_source, NULL::timestamptz AS pre_fight_predicted_at,
                'written_after_start'::text AS not_scored_reason
            FROM past_predictions
            WHERE fight_id IN (SELECT fight_id FROM late)
              AND prediction_source = 'pre_fight_archive'
        ),
        listed AS (
            SELECT * FROM best
            UNION ALL
            SELECT * FROM not_scored
        )
        SELECT listed.*,
            (SELECT fr.is_title_fight  FROM fight_results fr WHERE fr.fight_id = listed.fight_id LIMIT 1) AS is_title_fight,
            (SELECT fr.is_interim_title FROM fight_results fr WHERE fr.fight_id = listed.fight_id LIMIT 1) AS is_interim_title
        FROM listed
        LEFT JOIN fight_details fd ON fd.id = listed.fight_id
        LEFT JOIN LATERAL (
            SELECT position FROM upcoming_fights uf
            WHERE (
                (uf.fighter_a_id = listed.fighter_a_id AND uf.fighter_b_id = listed.fighter_b_id)
                OR
                (uf.fighter_a_id = listed.fighter_b_id AND uf.fighter_b_id = listed.fighter_a_id)
            )
            ORDER BY uf.scraped_at DESC
            LIMIT 1
        ) uf_pos ON TRUE
        ORDER BY COALESCE(uf_pos.position, fd.position, 999) ASC
    """), {"event_id": event_id}).mappings().all()

    if not rows:
        raise HTTPException(status_code=404, detail=f"No predictions found for event '{event_id}'")

    fights = [PastPredictionItem(**dict(r)) for r in rows]
    predicted = [f for f in fights if f.is_correct is not None]
    correct_count = sum(1 for f in predicted if f.is_correct)
    sample = fights[0]

    return PastPredictionEventDetail(
        event_id=event_id,
        event_name=sample.event_name,
        event_date=sample.event_date,
        fight_count=len(predicted),
        correct_count=correct_count,
        accuracy=correct_count / len(predicted) if predicted else 0.0,
        fights=fights,
    )


_FIGHT_COLS = """
    fight_id, event_id, event_name, event_date,
    fighter_a_id, fighter_b_id, fighter_a_name, fighter_b_name,
    weight_class, model_version, win_prob_a, win_prob_b,
    pred_method_ko_tko, pred_method_sub, pred_method_dec,
    predicted_winner_id, predicted_method,
    actual_winner_id, actual_method,
    is_correct, confidence, is_upset,
    features_json,
    prediction_source, pre_fight_predicted_at
"""

# CTE that deduplicates past_predictions to one row per fight, preferring
# pre_fight_archive over backfill so the scorecard shows leakage-free numbers.
_DEDUP_CTE = """
    WITH best AS (
        SELECT DISTINCT ON (fight_id)
            fight_id, event_id, event_name, event_date,
            fighter_a_id, fighter_b_id, fighter_a_name, fighter_b_name,
            weight_class, model_version, win_prob_a, win_prob_b,
            pred_method_ko_tko, pred_method_sub, pred_method_dec,
            predicted_winner_id, predicted_method,
            actual_winner_id, actual_method,
            is_correct, confidence, is_upset,
            features_json,
            prediction_source, pre_fight_predicted_at
        FROM scored_predictions
        ORDER BY fight_id,
                 CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
    )
"""


@router.get(
    "/stats",
    response_model=PastPredictionModalStats,
    summary="Conviction bucket and weight class accuracy breakdown for scorecard modals",
)
def get_past_prediction_stats(
    db: Session = Depends(get_db),
) -> PastPredictionModalStats:
    test_from = _test_date_from()
    _DATE_FILTER = "AND (:test_from = '' OR event_date >= CAST(:test_from AS date))"
    _params: dict = {"test_from": test_from}
    _BUCKET_CASE = """
        CASE
            WHEN confidence >= 0.30 THEN '30%+'
            WHEN confidence >= 0.20 THEN '20-30%'
            WHEN confidence >= 0.10 THEN '10-20%'
            ELSE 'Under 10%'
        END
    """

    # ── All predictions (dedup) ──────────────────────────────────────────────
    all_bucket_rows = db.execute(text(f"""
        WITH best AS (
            SELECT DISTINCT ON (fight_id) confidence, is_correct, weight_class
            FROM scored_predictions
            WHERE TRUE {_DATE_FILTER}
            ORDER BY fight_id,
                     CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
        )
        SELECT {_BUCKET_CASE} AS bucket,
               COUNT(*) AS fights,
               SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)::int AS correct
        FROM best
        WHERE confidence IS NOT NULL AND is_correct IS NOT NULL
        GROUP BY bucket
        ORDER BY MIN(confidence) DESC
    """), _params).mappings().all()

    _WC_ORDER = """
        CASE weight_class
            WHEN 'Heavyweight'            THEN 1
            WHEN 'Light Heavyweight'      THEN 2
            WHEN 'Middleweight'           THEN 3
            WHEN 'Welterweight'           THEN 4
            WHEN 'Lightweight'            THEN 5
            WHEN 'Featherweight'          THEN 6
            WHEN 'Bantamweight'           THEN 7
            WHEN 'Flyweight'              THEN 8
            WHEN 'Women''s Featherweight' THEN 9
            WHEN 'Women''s Bantamweight'  THEN 10
            WHEN 'Women''s Flyweight'     THEN 11
            WHEN 'Women''s Strawweight'   THEN 12
            ELSE 99
        END ASC
    """

    all_wc_rows = db.execute(text(f"""
        WITH best AS (
            SELECT DISTINCT ON (fight_id) weight_class, is_correct
            FROM scored_predictions
            WHERE TRUE {_DATE_FILTER}
            ORDER BY fight_id,
                     CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
        )
        SELECT weight_class,
               COUNT(*) AS fights,
               SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)::int AS correct
        FROM best
        WHERE weight_class IS NOT NULL AND is_correct IS NOT NULL
        GROUP BY weight_class
        ORDER BY {_WC_ORDER}
    """), _params).mappings().all()

    # ── Pre-fight only ───────────────────────────────────────────────────────
    pf_bucket_rows = db.execute(text(f"""
        SELECT {_BUCKET_CASE} AS bucket,
               COUNT(*) AS fights,
               SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)::int AS correct
        FROM scored_predictions
        WHERE prediction_source = 'pre_fight_archive'
          AND confidence IS NOT NULL AND is_correct IS NOT NULL
          {_DATE_FILTER}
        GROUP BY bucket
        ORDER BY MIN(confidence) DESC
    """), _params).mappings().all()

    pf_wc_rows = db.execute(text(f"""
        SELECT weight_class,
               COUNT(*) AS fights,
               SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)::int AS correct
        FROM scored_predictions
        WHERE prediction_source = 'pre_fight_archive'
          AND weight_class IS NOT NULL AND is_correct IS NOT NULL
          {_DATE_FILTER}
        GROUP BY weight_class
        ORDER BY {_WC_ORDER}
    """), _params).mappings().all()

    # ── Raw rows for Python-computed metrics (calibration, Brier, ROC-AUC) ────
    all_raw = db.execute(text("""
        WITH best AS (
            SELECT DISTINCT ON (fight_id)
                confidence, is_correct, win_prob_a, win_prob_b,
                actual_winner_id, fighter_a_id
            FROM scored_predictions
            WHERE (:test_from = '' OR event_date >= CAST(:test_from AS date))
            ORDER BY fight_id,
                     CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
        )
        SELECT * FROM best
        WHERE confidence IS NOT NULL AND is_correct IS NOT NULL
          AND win_prob_a IS NOT NULL AND win_prob_b IS NOT NULL
          AND actual_winner_id IS NOT NULL AND fighter_a_id IS NOT NULL
    """), _params).mappings().all()

    pf_raw = db.execute(text("""
        SELECT confidence, is_correct, win_prob_a, win_prob_b,
               actual_winner_id, fighter_a_id
        FROM scored_predictions
        WHERE prediction_source = 'pre_fight_archive'
          AND confidence IS NOT NULL AND is_correct IS NOT NULL
          AND win_prob_a IS NOT NULL AND win_prob_b IS NOT NULL
          AND actual_winner_id IS NOT NULL AND fighter_a_id IS NOT NULL
          AND (:test_from = '' OR event_date >= CAST(:test_from AS date))
    """), _params).mappings().all()

    # ── Backtested only (prediction_source = 'backfill') ─────────────────────
    bt_bucket_rows = db.execute(text(f"""
        SELECT {_BUCKET_CASE} AS bucket,
               COUNT(*) AS fights,
               SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)::int AS correct
        FROM scored_predictions
        WHERE prediction_source = 'backfill'
          AND confidence IS NOT NULL AND is_correct IS NOT NULL
          {_DATE_FILTER}
        GROUP BY bucket
        ORDER BY MIN(confidence) DESC
    """), _params).mappings().all()

    bt_wc_rows = db.execute(text(f"""
        SELECT weight_class,
               COUNT(*) AS fights,
               SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)::int AS correct
        FROM scored_predictions
        WHERE prediction_source = 'backfill'
          AND weight_class IS NOT NULL AND is_correct IS NOT NULL
          {_DATE_FILTER}
        GROUP BY weight_class
        ORDER BY {_WC_ORDER}
    """), _params).mappings().all()

    bt_raw = db.execute(text("""
        SELECT confidence, is_correct, win_prob_a, win_prob_b,
               actual_winner_id, fighter_a_id
        FROM scored_predictions
        WHERE prediction_source = 'backfill'
          AND confidence IS NOT NULL AND is_correct IS NOT NULL
          AND win_prob_a IS NOT NULL AND win_prob_b IS NOT NULL
          AND actual_winner_id IS NOT NULL AND fighter_a_id IS NOT NULL
          AND (:test_from = '' OR event_date >= CAST(:test_from AS date))
    """), _params).mappings().all()

    def _roc_auc(y_true: list, y_score: list) -> float | None:
        n_pos = sum(y_true)
        n_neg = len(y_true) - n_pos
        if n_pos == 0 or n_neg == 0:
            return None
        pairs = sorted(zip(y_score, y_true), key=lambda x: x[0], reverse=True)
        auc = 0.0
        pos_seen = 0
        i = 0
        while i < len(pairs):
            j = i
            while j < len(pairs) and pairs[j][0] == pairs[i][0]:
                j += 1
            group_pos = sum(1 for _, lbl in pairs[i:j] if lbl == 1)
            group_neg = (j - i) - group_pos
            auc += group_neg * pos_seen + 0.5 * group_pos * group_neg
            pos_seen += group_pos
            i = j
        return auc / (n_pos * n_neg)

    def _section_metrics(rows) -> tuple:
        conf_correct, conf_incorrect, brier_vals, y_true, y_score = [], [], [], [], []
        for r in rows:
            is_correct = bool(r["is_correct"])
            conf = float(r["confidence"])
            (conf_correct if is_correct else conf_incorrect).append(conf)
            a_won = str(r["actual_winner_id"]) == str(r["fighter_a_id"])
            y_true.append(1 if a_won else 0)
            y_score.append(float(r["win_prob_a"]))
            brier_vals.append((float(r["win_prob_a"]) - (1.0 if a_won else 0.0)) ** 2)
        avg_correct   = sum(conf_correct)   / len(conf_correct)   if conf_correct   else None
        avg_incorrect = sum(conf_incorrect) / len(conf_incorrect) if conf_incorrect else None
        brier = sum(brier_vals) / len(brier_vals) if brier_vals else None
        auc   = _roc_auc(y_true, y_score)
        bss = (1.0 - brier / 0.25) if brier is not None else None
        return avg_correct, avg_incorrect, brier, bss, auc

    def _buckets(rows: list) -> list[ConfBucket]:
        out = []
        for r in rows:
            f = int(r["fights"])
            c = int(r["correct"])
            out.append(ConfBucket(label=r["bucket"], fights=f, correct=c,
                                  accuracy=c / f if f else 0.0))
        return out

    def _wc(rows: list) -> list[WeightClassStat]:
        out = []
        for r in rows:
            f = int(r["fights"])
            c = int(r["correct"])
            out.append(WeightClassStat(weight_class=r["weight_class"], fights=f, correct=c,
                                       accuracy=c / f if f else 0.0))
        return out

    all_avg_correct, all_avg_incorrect, all_brier, all_bss, all_auc = _section_metrics(all_raw)
    pf_avg_correct,  pf_avg_incorrect,  pf_brier,  pf_bss,  pf_auc  = _section_metrics(pf_raw)
    bt_avg_correct,  bt_avg_incorrect,  bt_brier,  bt_bss,  bt_auc  = _section_metrics(bt_raw)

    # ── Calibration of the live displayed probabilities ──────────────────────
    # Bin live predictions by the probability shown for the model's PICK
    # (max of the two win probs). If the displayed number is honest, the actual
    # hit rate in each bin should track the predicted probability.
    calib_rows = db.execute(text("""
        WITH picks AS (
            SELECT GREATEST(win_prob_a, win_prob_b) AS p, is_correct
            FROM scored_predictions
            WHERE prediction_source = 'pre_fight_archive'
              AND is_correct IS NOT NULL
              AND win_prob_a IS NOT NULL AND win_prob_b IS NOT NULL
              AND (:test_from = '' OR event_date >= CAST(:test_from AS date))
        )
        SELECT
            CASE
                WHEN p >= 0.9 THEN '90-100%'
                WHEN p >= 0.8 THEN '80-90%'
                WHEN p >= 0.7 THEN '70-80%'
                WHEN p >= 0.6 THEN '60-70%'
                ELSE '50-60%'
            END AS label,
            AVG(p)                                       AS predicted,
            AVG(CASE WHEN is_correct THEN 1.0 ELSE 0.0 END) AS actual,
            COUNT(*)                                     AS fights
        FROM picks
        GROUP BY label
        ORDER BY MIN(p)
    """), {"test_from": test_from}).mappings().all()

    calibration_pre_fight = [
        CalibrationBin(
            label=r["label"],
            predicted=float(r["predicted"]),
            actual=float(r["actual"]),
            fights=int(r["fights"]),
        )
        for r in calib_rows
    ]

    # ── vs-Vegas comparison ───────────────────────────────────────────────────
    _VEGAS_CTE = """
        WITH best AS (
            SELECT DISTINCT ON (fight_id)
                implied_prob_a, win_prob_a, actual_winner_id, fighter_a_id, confidence
            FROM scored_predictions
            ORDER BY fight_id,
                     CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
        )
    """
    _VEGAS_COLS = """
        COUNT(*) AS sample_size,
        SUM(CASE WHEN
            (implied_prob_a > 0.5 AND actual_winner_id = fighter_a_id)
            OR (implied_prob_a <= 0.5 AND actual_winner_id != fighter_a_id)
            THEN 1 ELSE 0 END) AS vegas_correct,
        SUM(CASE WHEN
            (win_prob_a >= 0.5 AND actual_winner_id = fighter_a_id)
            OR (win_prob_a < 0.5 AND actual_winner_id != fighter_a_id)
            THEN 1 ELSE 0 END) AS model_correct,
        SUM(CASE WHEN
            (win_prob_a >= 0.5) != (implied_prob_a > 0.5)
            THEN 1 ELSE 0 END) AS disagree_count,
        SUM(CASE WHEN
            (win_prob_a >= 0.5) != (implied_prob_a > 0.5)
            AND ((win_prob_a >= 0.5 AND actual_winner_id = fighter_a_id)
                 OR (win_prob_a < 0.5 AND actual_winner_id != fighter_a_id))
            THEN 1 ELSE 0 END) AS disagree_correct
    """
    _VEGAS_WHERE = """
        WHERE implied_prob_a IS NOT NULL
          AND actual_winner_id IS NOT NULL
          AND win_prob_a IS NOT NULL
    """
    _BUCKET_CASE = """
        CASE
            WHEN confidence >= 0.30 THEN '30%+'
            WHEN confidence >= 0.20 THEN '20-30%'
            WHEN confidence >= 0.10 THEN '10-20%'
            ELSE 'Under 10%'
        END
    """

    vegas_row = db.execute(text(f"""
        {_VEGAS_CTE}
        SELECT {_VEGAS_COLS}
        FROM best
        {_VEGAS_WHERE}
    """)).mappings().first()

    vegas_bucket_rows = db.execute(text(f"""
        {_VEGAS_CTE}
        SELECT
            ({_BUCKET_CASE}) AS bucket,
            {_VEGAS_COLS}
        FROM best
        {_VEGAS_WHERE}
        GROUP BY bucket
        ORDER BY MIN(confidence) DESC
    """)).mappings().all()

    vegas_cmp = None
    if vegas_row and int(vegas_row["sample_size"]) > 0:
        n = int(vegas_row["sample_size"])
        vc = int(vegas_row["vegas_correct"])
        mc = int(vegas_row["model_correct"])
        dc = int(vegas_row["disagree_count"])
        dcc = int(vegas_row["disagree_correct"])

        by_conviction = []
        for br in vegas_bucket_rows:
            bn = int(br["sample_size"])
            bdc = int(br["disagree_count"])
            bdcc = int(br["disagree_correct"])
            by_conviction.append(VegasBucketStat(
                label=br["bucket"],
                sample_size=bn,
                model_accuracy=int(br["model_correct"]) / bn if bn else 0.0,
                vegas_accuracy=int(br["vegas_correct"]) / bn if bn else 0.0,
                disagree_count=bdc,
                disagree_accuracy=(bdcc / bdc) if bdc > 0 else None,
            ))

        vegas_cmp = VegasComparison(
            sample_size=n,
            vegas_accuracy=vc / n,
            model_accuracy=mc / n,
            disagree_count=dc,
            disagree_accuracy=(dcc / dc) if dc > 0 else None,
            by_conviction=by_conviction,
        )

    # ── vs-Vegas (pre_fight_archive only — genuinely no look-ahead) ──────────
    _VEGAS_PF_CTE = """
        WITH best AS (
            SELECT implied_prob_a, win_prob_a, actual_winner_id, fighter_a_id, confidence
            FROM scored_predictions
            WHERE prediction_source = 'pre_fight_archive'
        )
    """

    vegas_pf_row = db.execute(text(f"""
        {_VEGAS_PF_CTE}
        SELECT {_VEGAS_COLS}
        FROM best
        {_VEGAS_WHERE}
    """)).mappings().first()

    vegas_pf_bucket_rows = db.execute(text(f"""
        {_VEGAS_PF_CTE}
        SELECT
            ({_BUCKET_CASE}) AS bucket,
            {_VEGAS_COLS}
        FROM best
        {_VEGAS_WHERE}
        GROUP BY bucket
        ORDER BY MIN(confidence) DESC
    """)).mappings().all()

    vegas_pf_cmp = None
    if vegas_pf_row and int(vegas_pf_row["sample_size"]) > 0:
        n = int(vegas_pf_row["sample_size"])
        vc = int(vegas_pf_row["vegas_correct"])
        mc = int(vegas_pf_row["model_correct"])
        dc = int(vegas_pf_row["disagree_count"])
        dcc = int(vegas_pf_row["disagree_correct"])

        by_conviction = []
        for br in vegas_pf_bucket_rows:
            bn = int(br["sample_size"])
            bdc = int(br["disagree_count"])
            bdcc = int(br["disagree_correct"])
            by_conviction.append(VegasBucketStat(
                label=br["bucket"],
                sample_size=bn,
                model_accuracy=int(br["model_correct"]) / bn if bn else 0.0,
                vegas_accuracy=int(br["vegas_correct"]) / bn if bn else 0.0,
                disagree_count=bdc,
                disagree_accuracy=(bdcc / bdc) if bdc > 0 else None,
            ))

        vegas_pf_cmp = VegasComparison(
            sample_size=n,
            vegas_accuracy=vc / n,
            model_accuracy=mc / n,
            disagree_count=dc,
            disagree_accuracy=(dcc / dc) if dc > 0 else None,
            by_conviction=by_conviction,
        )

    # ── vs-Vegas (backfill only — backtested corrected model) ────────────────
    _VEGAS_BT_CTE = """
        WITH best AS (
            SELECT implied_prob_a, win_prob_a, actual_winner_id, fighter_a_id, confidence
            FROM scored_predictions
            WHERE prediction_source = 'backfill'
        )
    """

    vegas_bt_row = db.execute(text(f"""
        {_VEGAS_BT_CTE}
        SELECT {_VEGAS_COLS}
        FROM best
        {_VEGAS_WHERE}
    """)).mappings().first()

    vegas_bt_bucket_rows = db.execute(text(f"""
        {_VEGAS_BT_CTE}
        SELECT
            ({_BUCKET_CASE}) AS bucket,
            {_VEGAS_COLS}
        FROM best
        {_VEGAS_WHERE}
        GROUP BY bucket
        ORDER BY MIN(confidence) DESC
    """)).mappings().all()

    vegas_bt_cmp = None
    if vegas_bt_row and int(vegas_bt_row["sample_size"]) > 0:
        n = int(vegas_bt_row["sample_size"])
        vc = int(vegas_bt_row["vegas_correct"])
        mc = int(vegas_bt_row["model_correct"])
        dc = int(vegas_bt_row["disagree_count"])
        dcc = int(vegas_bt_row["disagree_correct"])

        by_conviction = []
        for br in vegas_bt_bucket_rows:
            bn = int(br["sample_size"])
            bdc = int(br["disagree_count"])
            bdcc = int(br["disagree_correct"])
            by_conviction.append(VegasBucketStat(
                label=br["bucket"],
                sample_size=bn,
                model_accuracy=int(br["model_correct"]) / bn if bn else 0.0,
                vegas_accuracy=int(br["vegas_correct"]) / bn if bn else 0.0,
                disagree_count=bdc,
                disagree_accuracy=(bdcc / bdc) if bdc > 0 else None,
            ))

        vegas_bt_cmp = VegasComparison(
            sample_size=n,
            vegas_accuracy=vc / n,
            model_accuracy=mc / n,
            disagree_count=dc,
            disagree_accuracy=(dcc / dc) if dc > 0 else None,
            by_conviction=by_conviction,
        )

    return PastPredictionModalStats(
        all=ModalStatsSection(
            conf_buckets=_buckets(all_bucket_rows),
            weight_classes=_wc(all_wc_rows),
            avg_conf_correct=all_avg_correct,
            avg_conf_incorrect=all_avg_incorrect,
            brier_score=all_brier,
            brier_skill_score=all_bss,
            roc_auc=all_auc,
        ),
        pre_fight=ModalStatsSection(
            conf_buckets=_buckets(pf_bucket_rows),
            weight_classes=_wc(pf_wc_rows),
            avg_conf_correct=pf_avg_correct,
            avg_conf_incorrect=pf_avg_incorrect,
            brier_score=pf_brier,
            brier_skill_score=pf_bss,
            roc_auc=pf_auc,
        ),
        backtest=ModalStatsSection(
            conf_buckets=_buckets(bt_bucket_rows),
            weight_classes=_wc(bt_wc_rows),
            avg_conf_correct=bt_avg_correct,
            avg_conf_incorrect=bt_avg_incorrect,
            brier_score=bt_brier,
            brier_skill_score=bt_bss,
            roc_auc=bt_auc,
        ),
        vegas=vegas_cmp,
        vegas_pre_fight=vegas_pf_cmp,
        vegas_backtest=vegas_bt_cmp,
        calibration_pre_fight=calibration_pre_fight,
    )


@router.get(
    "/fights",
    response_model=PastPredictionFightsResponse,
    summary="Search past predictions by fighter name",
)
def search_past_prediction_fights(
    search: str | None = Query(None, description="Fighter name search term (optional)"),
    year: int | None = Query(None, description="Filter by year"),
    prediction_source: str | None = Query(None, description="Filter by prediction_source (e.g. 'pre_fight_archive')"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> PastPredictionFightsResponse:
    params: dict = {}
    conditions: list[str] = []

    if search:
        conditions.append(
            "(LOWER(fighter_a_name) LIKE LOWER(:search) OR LOWER(fighter_b_name) LIKE LOWER(:search))"
        )
        params["search"] = f"%{search}%"
    if year:
        conditions.append("EXTRACT(YEAR FROM event_date) = :year")
        params["year"] = year

    if prediction_source:
        # Direct query — pre_fight_archive rows are already 1-per-fight by construction
        params["prediction_source"] = prediction_source
        source_conditions = ["prediction_source = :prediction_source"] + conditions
        where = "WHERE " + " AND ".join(source_conditions)

        total: int = db.execute(text(f"""
            SELECT COUNT(*) FROM scored_predictions {where}
        """), params).scalar() or 0

        params["limit"]  = page_size
        params["offset"] = (page - 1) * page_size

        rows = db.execute(text(f"""
            SELECT pp.*
            FROM (
                SELECT {_FIGHT_COLS},
                    (SELECT fr.is_title_fight  FROM fight_results fr WHERE fr.fight_id = scored_predictions.fight_id LIMIT 1) AS is_title_fight,
                    (SELECT fr.is_interim_title FROM fight_results fr WHERE fr.fight_id = scored_predictions.fight_id LIMIT 1) AS is_interim_title
                FROM scored_predictions
                {where}
            ) pp
            LEFT JOIN fight_details fd ON fd.id = pp.fight_id
            LEFT JOIN LATERAL (
                SELECT uf.position FROM upcoming_fights uf
                WHERE (uf.fighter_a_id = pp.fighter_a_id AND uf.fighter_b_id = pp.fighter_b_id)
                   OR (uf.fighter_a_id = pp.fighter_b_id AND uf.fighter_b_id = pp.fighter_a_id)
                ORDER BY uf.scraped_at DESC LIMIT 1
            ) uf_pos ON TRUE
            ORDER BY pp.event_date DESC, COALESCE(fd.position, uf_pos.position, 999) ASC
            LIMIT :limit OFFSET :offset
        """), params).mappings().all()
    else:
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        total = db.execute(text(f"""
            WITH best AS (
                SELECT DISTINCT ON (fight_id) *
                FROM scored_predictions
                ORDER BY fight_id,
                         CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
            )
            SELECT COUNT(*) FROM best {where}
        """), params).scalar() or 0

        params["limit"]  = page_size
        params["offset"] = (page - 1) * page_size

        rows = db.execute(text(f"""
            WITH best AS (
                SELECT DISTINCT ON (fight_id)
                    fight_id, event_id, event_name, event_date,
                    fighter_a_id, fighter_b_id, fighter_a_name, fighter_b_name,
                    weight_class, win_prob_a, win_prob_b,
                    pred_method_ko_tko, pred_method_sub, pred_method_dec,
                    predicted_winner_id, predicted_method,
                    actual_winner_id, actual_method,
                    is_correct, confidence, is_upset,
                    prediction_source, pre_fight_predicted_at,
                    (SELECT fr.is_title_fight  FROM fight_results fr WHERE fr.fight_id = scored_predictions.fight_id LIMIT 1) AS is_title_fight,
                    (SELECT fr.is_interim_title FROM fight_results fr WHERE fr.fight_id = scored_predictions.fight_id LIMIT 1) AS is_interim_title
                FROM scored_predictions
                ORDER BY fight_id,
                         CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
            )
            SELECT best.*
            FROM best
            LEFT JOIN fight_details fd ON fd.id = best.fight_id
            LEFT JOIN LATERAL (
                SELECT uf.position FROM upcoming_fights uf
                WHERE (uf.fighter_a_id = best.fighter_a_id AND uf.fighter_b_id = best.fighter_b_id)
                   OR (uf.fighter_a_id = best.fighter_b_id AND uf.fighter_b_id = best.fighter_a_id)
                ORDER BY uf.scraped_at DESC LIMIT 1
            ) uf_pos ON TRUE
            {where}
            ORDER BY best.event_date DESC, COALESCE(fd.position, uf_pos.position, 999) ASC
            LIMIT :limit OFFSET :offset
        """), params).mappings().all()

    return PastPredictionFightsResponse(
        data=[PastPredictionItem(**dict(r)) for r in rows],
        total=total,
        total_pages=math.ceil(total / page_size) if total else 0,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/fights/{fight_id}",
    response_model=PastPredictionItem,
    summary="Single past prediction by fight ID",
)
def get_past_prediction_fight(
    fight_id: str,
    db: Session = Depends(get_db),
) -> PastPredictionItem:
    row = db.execute(text(f"""
        SELECT DISTINCT ON (fight_id) {_FIGHT_COLS},
            (SELECT fr.is_title_fight  FROM fight_results fr WHERE fr.fight_id = scored_predictions.fight_id LIMIT 1) AS is_title_fight,
            (SELECT fr.is_interim_title FROM fight_results fr WHERE fr.fight_id = scored_predictions.fight_id LIMIT 1) AS is_interim_title
        FROM scored_predictions
        WHERE fight_id = :fight_id
        ORDER BY fight_id,
                 CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
    """), {"fight_id": fight_id}).mappings().first()

    if row is None:
        raise HTTPException(status_code=404, detail=f"No prediction found for fight '{fight_id}'")

    return PastPredictionItem(**dict(row))


@router.get(
    "/fights/{fight_id}/breakdown",
    response_model=FightBreakdown,
    summary="Style percentiles as of the bout date, and the stored reasons of the model that made the pick",
)
def get_past_prediction_fight_breakdown(
    fight_id: str,
    db: Session = Depends(get_db),
) -> FightBreakdown:
    # The same row /fights/{fight_id} shows: scored rows only, the live
    # pre-fight archive preferred over the after-the-fact backfill.
    row = db.execute(text("""
        SELECT DISTINCT ON (fight_id)
            fight_id, event_date, weight_class, fighter_a_id, fighter_b_id,
            win_prob_a, features_json, explanation_json, explanation_status
        FROM scored_predictions
        WHERE fight_id = :fight_id
        ORDER BY fight_id,
                 CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
    """), {"fight_id": fight_id}).mappings().first()

    if row is None:
        raise HTTPException(status_code=404, detail=f"No prediction found for fight '{fight_id}'")

    # Style as of the bout date: the bout itself and everything after it stay out.
    return build_breakdown(
        db.connection(), weight_class=row["weight_class"],
        fighter_ids=(row["fighter_a_id"], row["fighter_b_id"]), as_of=row["event_date"],
        pred=dict(row), fight_ref=f"past fight {fight_id}",
    )
