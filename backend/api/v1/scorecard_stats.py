"""The scorecard modal's numbers (GET /past-predictions/stats), from one query.

One read of scored_predictions - never the table - feeds every section, and
the buckets, weight classes, calibration and vs-Vegas counts are computed here.
It replaced 16 queries, one round trip each (2026-12-01).

Every count reproduces the SQL it replaced, NULL handling included, so the
modal's numbers did not change. tests/test_scorecard_stats.py checks that.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

from schemas.past_prediction import (
    CalibrationBin,
    ConfBucket,
    ModalStatsSection,
    PastPredictionModalStats,
    VegasBucketStat,
    VegasComparison,
    WeightClassStat,
)

# Each row carries two flags for the dedup rule - one row per fight, the
# pre-fight archive over the backfill - because the sections apply it to
# different windows: is_best over every date (the vs-Vegas sections) and
# is_best_test within the test window (the "all" section).
STATS_SQL = """
    WITH best AS (
        SELECT DISTINCT ON (fight_id) fight_id, prediction_source
        FROM scored_predictions
        ORDER BY fight_id,
                 CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
    ),
    best_test AS (
        SELECT DISTINCT ON (fight_id) fight_id, prediction_source
        FROM scored_predictions
        WHERE (:test_from = '' OR event_date >= CAST(:test_from AS date))
        ORDER BY fight_id,
                 CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
    )
    SELECT sp.prediction_source, sp.confidence, sp.is_correct, sp.weight_class,
           sp.win_prob_a, sp.win_prob_b, sp.implied_prob_a,
           sp.actual_winner_id, sp.fighter_a_id,
           (sp.event_date IS NOT NULL
            AND (:test_from = '' OR sp.event_date >= CAST(:test_from AS date))) AS in_test,
           (b.fight_id IS NOT NULL)  AS is_best,
           (bt.fight_id IS NOT NULL) AS is_best_test
    FROM scored_predictions sp
    LEFT JOIN best b       ON b.fight_id = sp.fight_id
                          AND b.prediction_source IS NOT DISTINCT FROM sp.prediction_source
    LEFT JOIN best_test bt ON bt.fight_id = sp.fight_id
                          AND bt.prediction_source IS NOT DISTINCT FROM sp.prediction_source
"""

WC_RANK = {
    "Heavyweight": 1, "Light Heavyweight": 2, "Middleweight": 3, "Welterweight": 4,
    "Lightweight": 5, "Featherweight": 6, "Bantamweight": 7, "Flyweight": 8,
    "Women's Featherweight": 9, "Women's Bantamweight": 10,
    "Women's Flyweight": 11, "Women's Strawweight": 12,
}


def conf_bucket(conf: float | None) -> str:
    # The SQL CASE this replaces sent a NULL confidence to its last branch.
    if conf is not None:
        if conf >= 0.30:
            return "30%+"
        if conf >= 0.20:
            return "20-30%"
        if conf >= 0.10:
            return "10-20%"
    return "Under 10%"


def _group(rows: list[dict], key) -> dict:
    out: dict = {}
    for r in rows:
        out.setdefault(key(r), []).append(r)
    return out


def _by_min_conf_desc(groups: dict) -> list:
    """Groups ordered by their lowest confidence, highest first. A group with
    no confidence at all comes first, where Postgres sorts NULL in DESC order."""
    def key(item):
        confs = [r["confidence"] for r in item[1] if r["confidence"] is not None]
        return (0, 0.0) if not confs else (1, -min(confs))
    return sorted(groups.items(), key=key)


def _accuracy_buckets(rows: list[dict]) -> list[ConfBucket]:
    rows = [r for r in rows if r["confidence"] is not None and r["is_correct"] is not None]
    out = []
    for label, g in _by_min_conf_desc(_group(rows, lambda r: conf_bucket(r["confidence"]))):
        c = sum(1 for r in g if r["is_correct"])
        out.append(ConfBucket(label=label, fights=len(g), correct=c, accuracy=c / len(g)))
    return out


def _weight_classes(rows: list[dict]) -> list[WeightClassStat]:
    rows = [r for r in rows if r["weight_class"] is not None and r["is_correct"] is not None]
    groups = _group(rows, lambda r: r["weight_class"])
    out = []
    for wc in sorted(groups, key=lambda w: (WC_RANK.get(w, 99), w)):
        g = groups[wc]
        c = sum(1 for r in g if r["is_correct"])
        out.append(WeightClassStat(weight_class=wc, fights=len(g), correct=c, accuracy=c / len(g)))
    return out


def roc_auc(y_true: list, y_score: list) -> float | None:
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


_RAW = ("confidence", "is_correct", "win_prob_a", "win_prob_b", "actual_winner_id", "fighter_a_id")


def _section(rows: list[dict]) -> ModalStatsSection:
    conf_correct, conf_incorrect, brier_vals, y_true, y_score = [], [], [], [], []
    for r in rows:
        if r["confidence"] is not None and r["is_correct"] is not None:
            (conf_correct if r["is_correct"] else conf_incorrect).append(float(r["confidence"]))
        # Brier and AUC need a winner: a draw or no contest (no actual winner) has
        # no yes/no outcome for fighter A, so it is left out of both.
        if any(r[k] is None for k in _RAW):
            continue
        a_won = str(r["actual_winner_id"]) == str(r["fighter_a_id"])
        y_true.append(1 if a_won else 0)
        y_score.append(float(r["win_prob_a"]))
        brier_vals.append((float(r["win_prob_a"]) - (1.0 if a_won else 0.0)) ** 2)
    brier = sum(brier_vals) / len(brier_vals) if brier_vals else None
    return ModalStatsSection(
        conf_buckets=_accuracy_buckets(rows),
        weight_classes=_weight_classes(rows),
        avg_conf_correct=sum(conf_correct) / len(conf_correct) if conf_correct else None,
        avg_conf_incorrect=sum(conf_incorrect) / len(conf_incorrect) if conf_incorrect else None,
        brier_score=brier,
        brier_skill_score=(1.0 - brier / 0.25) if brier is not None else None,
        roc_auc=roc_auc(y_true, y_score),
    )


def _calibration_label(p: float) -> str:
    if p >= 0.9:
        return "90-100%"
    if p >= 0.8:
        return "80-90%"
    if p >= 0.7:
        return "70-80%"
    if p >= 0.6:
        return "60-70%"
    return "50-60%"


def _calibration(rows: list[dict]) -> list[CalibrationBin]:
    """Live picks binned by the probability shown for the pick. If the shown
    number is honest, each bin's hit rate tracks its predicted probability."""
    groups: dict = {}
    for r in rows:
        if r["is_correct"] is None or r["win_prob_a"] is None or r["win_prob_b"] is None:
            continue
        p = max(r["win_prob_a"], r["win_prob_b"])
        groups.setdefault(_calibration_label(p), []).append((p, r["is_correct"]))
    return [
        CalibrationBin(
            label=label,
            predicted=sum(p for p, _ in g) / len(g),
            actual=sum(1.0 for _, ok in g if ok) / len(g),
            fights=len(g),
        )
        for label, g in sorted(groups.items(), key=lambda kv: min(p for p, _ in kv[1]))
    ]


def _vegas_counts(rows: list[dict]) -> dict[str, int]:
    """The counts SQL gave. With fighter_a_id NULL, "A won" and "A lost" are
    both unknown, so the fight counts toward neither side being right. A draw or
    no contest (no actual winner) is the same: both picked a winner, so both
    are wrong."""
    n = vc = mc = dc = dcc = 0
    for r in rows:
        imp, wpa = r["implied_prob_a"], r["win_prob_a"]
        known = r["fighter_a_id"] is not None
        a_won = known and r["actual_winner_id"] == r["fighter_a_id"]
        a_lost = known and r["actual_winner_id"] is not None and r["actual_winner_id"] != r["fighter_a_id"]
        model_right = (wpa >= 0.5 and a_won) or (wpa < 0.5 and a_lost)
        disagree = (wpa >= 0.5) != (imp > 0.5)
        n += 1
        vc += bool((imp > 0.5 and a_won) or (imp <= 0.5 and a_lost))
        mc += bool(model_right)
        dc += bool(disagree)
        dcc += bool(disagree and model_right)
    return {"n": n, "vc": vc, "mc": mc, "dc": dc, "dcc": dcc}


def _vegas(rows: list[dict]) -> VegasComparison | None:
    rows = [r for r in rows if r["implied_prob_a"] is not None
            and r["is_correct"] is not None and r["win_prob_a"] is not None]
    t = _vegas_counts(rows)
    if t["n"] == 0:
        return None
    by_conviction = []
    for label, g in _by_min_conf_desc(_group(rows, lambda r: conf_bucket(r["confidence"]))):
        b = _vegas_counts(g)
        by_conviction.append(VegasBucketStat(
            label=label,
            sample_size=b["n"],
            model_accuracy=b["mc"] / b["n"],
            vegas_accuracy=b["vc"] / b["n"],
            disagree_count=b["dc"],
            disagree_accuracy=(b["dcc"] / b["dc"]) if b["dc"] > 0 else None,
        ))
    return VegasComparison(
        sample_size=t["n"],
        vegas_accuracy=t["vc"] / t["n"],
        model_accuracy=t["mc"] / t["n"],
        disagree_count=t["dc"],
        disagree_accuracy=(t["dcc"] / t["dc"]) if t["dc"] > 0 else None,
        by_conviction=by_conviction,
    )


def stats_from_rows(rows: list[dict]) -> PastPredictionModalStats:
    pf = [r for r in rows if r["prediction_source"] == "pre_fight_archive"]
    bt = [r for r in rows if r["prediction_source"] == "backfill"]
    pf_test = [r for r in pf if r["in_test"]]
    return PastPredictionModalStats(
        all=_section([r for r in rows if r["is_best_test"]]),
        pre_fight=_section(pf_test),
        backtest=_section([r for r in bt if r["in_test"]]),
        # The vs-Vegas sections have always covered every date, not the test window.
        vegas=_vegas([r for r in rows if r["is_best"]]),
        vegas_pre_fight=_vegas(pf),
        vegas_backtest=_vegas(bt),
        calibration_pre_fight=_calibration(pf_test),
    )


def build_stats(conn: Connection, test_from: str) -> PastPredictionModalStats:
    rows = [dict(r) for r in conn.execute(text(STATS_SQL), {"test_from": test_from}).mappings().all()]
    return stats_from_rows(rows)
