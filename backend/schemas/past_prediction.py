"""schemas/past_prediction.py — Pydantic v2 schemas for past predictions endpoint."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel


class PastPredictionItem(BaseModel):
    # Fight context
    fight_id: str
    event_id: Optional[str] = None
    event_name: Optional[str] = None
    event_date: Optional[date] = None
    fighter_a_id: Optional[str] = None
    fighter_b_id: Optional[str] = None
    fighter_a_name: Optional[str] = None
    fighter_b_name: Optional[str] = None
    # fighter_details "LAST" by id. The names above are copies stored with the
    # prediction; a list that shows surnames only uses these.
    fighter_a_last: Optional[str] = None
    fighter_b_last: Optional[str] = None
    weight_class: Optional[str] = None
    is_title_fight: Optional[bool] = None
    is_interim_title: Optional[bool] = None
    is_bmf: Optional[bool] = None  # BMF belt: never a title fight
    model_version: Optional[str] = None
    # Prediction
    win_prob_a: Optional[float] = None
    win_prob_b: Optional[float] = None
    pred_method_ko_tko: Optional[float] = None
    pred_method_sub: Optional[float] = None
    pred_method_dec: Optional[float] = None
    predicted_winner_id: Optional[str] = None
    predicted_method: Optional[str] = None
    # Actual result
    actual_winner_id: Optional[str] = None
    actual_method: Optional[str] = None
    # Metrics
    is_correct: Optional[bool] = None
    confidence: Optional[float] = None
    is_upset: Optional[bool] = None
    # Vegas moneyline (American odds) for each fighter, captured before the
    # fight's card section started. Null when there was no line, or when it was
    # captured after the start (the scored_predictions view blanks those).
    odds_a: Optional[int] = None
    odds_b: Optional[int] = None
    # Feature breakdown
    features_json: Optional[Dict[str, Any]] = None
    # Data quality / provenance
    prediction_source: Optional[str] = None          # 'pre_fight_archive' | 'backfill'
    pre_fight_predicted_at: Optional[datetime] = None # when the pre-fight prediction was made
    # Set when the fight is listed but its prediction is not scored. Only
    # 'written_after_start' today (migration 011): the live prediction was
    # written after the fight's card section began. Every prediction field is
    # null on such a row so it cannot be read as a right or wrong pick.
    not_scored_reason: Optional[str] = None

    model_config = {"from_attributes": True}


class PastPredictionSummary(BaseModel):
    total_fights: int
    correct: int
    accuracy: float
    model_name: str = ""      # deployed win/loss model, pinned in ml/train.py (from metrics.json)
    n_features: int = 0       # input columns of the loaded win/loss model; drifts weekly with feature selection
    test_ece: float | None = None  # held-out test-set calibration error of the deployed model (from metrics.json)
    high_conf_fights: int     # confidence >= 0.65
    high_conf_correct: int
    high_conf_accuracy: float
    date_from: str
    date_to: str
    available_years: list[int] = []
    avg_confidence: float = 0.0
    # Live track record (prediction_source = 'pre_fight_archive') — predictions
    # frozen before each event, exactly as called. Never rewritten.
    pre_fight_total: int = 0
    pre_fight_correct: int = 0
    pre_fight_accuracy: float = 0.0
    pre_fight_avg_confidence: float = 0.0
    # Live predictions split at the July 2026 feature fixes (pipeline_version):
    # legacy ones used the buggy streak and win_rate_diff inputs.
    pre_fight_legacy_total: int = 0
    pre_fight_corrected_total: int = 0
    pre_fight_corrected_correct: int = 0
    pre_fight_corrected_accuracy: float = 0.0
    pre_fight_high_conf_fights: int = 0
    pre_fight_high_conf_correct: int = 0
    pre_fight_high_conf_accuracy: float = 0.0
    # Backtested (prediction_source = 'backfill') — the corrected model
    # reconstructed over past fights. Not a live record; benefits from hindsight
    # in the code (features rebuilt after the fact), though not in the data.
    backtest_total: int = 0
    backtest_correct: int = 0
    backtest_accuracy: float = 0.0
    backtest_avg_confidence: float = 0.0
    backtest_high_conf_fights: int = 0
    backtest_high_conf_correct: int = 0
    backtest_high_conf_accuracy: float = 0.0
    # Live vs Vegas baseline — the "versus what baseline" context, on the subset
    # of live fights that carry Vegas odds. Surfaced on the headline card, not
    # buried, because it is the first question anyone asks of a fight predictor.
    baseline_sample: int = 0                    # live fights with Vegas odds
    baseline_vegas_accuracy: float = 0.0        # always-pick-favorite on those fights
    baseline_model_accuracy: float = 0.0        # model on those same fights
    baseline_disagree_count: int = 0            # fights where model disagreed with Vegas
    baseline_disagree_accuracy: Optional[float] = None  # model accuracy when it disagreed
    baseline_vegas_correct: int = 0             # counts behind the two accuracies above,
    baseline_model_correct: int = 0             # so the page can show "173 of 298"
    # Live method pick vs always guessing Decision. Any method accuracy on the
    # site is shown beside this baseline; so far the pick has not beaten it.
    method_total: int = 0                       # live fights with a method pick and a result
    method_correct: int = 0                     # method pick matched the result
    method_decision_count: int = 0              # fights that went to a decision


class PastPredictionsResponse(BaseModel):
    summary: PastPredictionSummary
    recent: list[PastPredictionItem]


class PastPredictionEventItem(BaseModel):
    event_id: str
    event_name: Optional[str] = None
    event_date: Optional[date] = None
    fight_count: int
    correct_count: int
    accuracy: float


class PastPredictionEventsResponse(BaseModel):
    data: list[PastPredictionEventItem]
    total: int
    total_pages: int
    page: int
    page_size: int


class PastPredictionEventDetail(BaseModel):
    event_id: str
    event_name: Optional[str] = None
    event_date: Optional[date] = None
    fight_count: int
    correct_count: int
    accuracy: float
    fights: list[PastPredictionItem]


class PastPredictionFightsResponse(BaseModel):
    data: list[PastPredictionItem]
    total: int
    total_pages: int
    page: int
    page_size: int


# ── Modal stats ───────────────────────────────────────────────────────────────

class ConfBucket(BaseModel):
    label: str
    fights: int
    correct: int
    accuracy: float


class WeightClassStat(BaseModel):
    weight_class: str
    fights: int
    correct: int
    accuracy: float


class ModalStatsSection(BaseModel):
    conf_buckets: list[ConfBucket]
    weight_classes: list[WeightClassStat]
    avg_conf_correct: Optional[float] = None
    avg_conf_incorrect: Optional[float] = None
    brier_score: Optional[float] = None
    brier_skill_score: Optional[float] = None
    roc_auc: Optional[float] = None


class VegasBucketStat(BaseModel):
    label: str
    sample_size: int
    model_accuracy: float
    vegas_accuracy: float
    disagree_count: int
    disagree_accuracy: Optional[float] = None


class VegasComparison(BaseModel):
    sample_size: int
    vegas_accuracy: float
    model_accuracy: float
    disagree_count: int
    disagree_accuracy: Optional[float] = None
    by_conviction: list[VegasBucketStat] = []


class CalibrationBin(BaseModel):
    label: str                # e.g. "70-80%"
    predicted: float          # mean predicted win prob of the pick in this bin
    actual: float             # actual hit rate of picks in this bin
    fights: int


class PastPredictionModalStats(BaseModel):
    all: ModalStatsSection          # deprecated blended view — kept for back-compat
    pre_fight: ModalStatsSection    # live track record (pre_fight_archive)
    backtest: ModalStatsSection     # corrected model, reconstructed (backfill)
    vegas: Optional[VegasComparison] = None
    vegas_pre_fight: Optional[VegasComparison] = None
    vegas_backtest: Optional[VegasComparison] = None
    calibration_pre_fight: list[CalibrationBin] = []  # are displayed live probs honest?
