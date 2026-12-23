"""ml/walk_forward.py - expanding-window walk-forward backtest (research only).

For every quarterly block from --start on, each configuration is trained on
fights before the block and scored on the block.  Feature selection runs
inside the fold too, so no block's outcomes help choose its features.

Configurations (non-debut fights unless named otherwise):
  stale_fixed      today's setup: train split (first 70%, ending 2022-04-16)
                   with today's selected_features.json, never refit
  stale_insplit    the same train split, features selected on it alone
  wf_lr            logistic regression refit on every fight before the block
  wf_lr_platt      LR on fights before the 6-month slice, Platt on the slice
  wf_rf, wf_xgb    diagnostics; XGBoost stops early on the slice
  wf_lr_noweight   wf_lr without weight_diff_lbs
  wf_lr_prevweight wf_lr with weight_diff_lbs replaced by the point-in-time
                   prev_weight_diff_lbs (each fighter's previous bout class)
  wf_lr_debuts     wf_lr trained and scored on every fight, debuts included

Reads the database (SELECT only) to build the matrix and to join the Vegas
odds stored on pre_fight_archive rows.  Writes only to --out-dir.

Usage:
    cd backend && python -m ml.walk_forward --out-dir PATH [--matrix PATH]
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest, rankdata
from sklearn.linear_model import LogisticRegression

_HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_HERE))

from features.selection import select_features  # noqa: E402
from ml.train import (  # noqa: E402
    _candidate_models,
    _expected_calibration_error,
    _fit_pipeline,
)

logger = logging.getLogger(__name__)

SEL_PATH = _HERE / "features" / "selected_features.json"
CATEGORICAL = ["weight_class"]
META = frozenset({"has_debutant", "prev_weight_diff_lbs", "diff_debut"})
SLICE_MONTHS = 6
STALE_TRAIN_FRACTION = 0.70

_WC_LBS = {
    "Women's Strawweight": 115, "Women's Flyweight": 125,
    "Women's Bantamweight": 135, "Women's Featherweight": 145,
    "Flyweight": 125, "Bantamweight": 135, "Featherweight": 145,
    "Lightweight": 155, "Welterweight": 170, "Middleweight": 185,
    "Light Heavyweight": 205, "Heavyweight": 265,
}


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------

def _load_matrix(path: Path | None, out_dir: Path) -> pd.DataFrame:
    if path is None:
        from features.pipeline import build_training_matrix
        path = out_dir / "matrix_with_debuts.parquet"
        if not path.exists():
            build_training_matrix(save_path=path, include_debuts=True)
    mat = pd.read_parquet(path)
    mat["event_date"] = pd.to_datetime(mat["event_date"])
    return mat.sort_values("event_date").reset_index(drop=True)


def _add_prev_weight(mat: pd.DataFrame) -> pd.DataFrame:
    """prev_weight_diff_lbs: A's previous-bout weight class minus B's, in lbs.

    Point-in-time by construction (a fighter's bout before this one), unlike
    weight_diff_lbs, which uses the weight on today's profile.  NaN for a
    debut or a catch-weight previous bout.
    """
    from features.extractors import get_fights_long_df
    long = get_fights_long_df()[["fighter_id", "fight_id", "date_proper", "weight_class"]]
    long = long.drop_duplicates(["fighter_id", "fight_id"]).copy()
    long["date_proper"] = pd.to_datetime(long["date_proper"])
    long = long.sort_values(["fighter_id", "date_proper", "fight_id"])
    long["prev_lbs"] = long.groupby("fighter_id")["weight_class"].shift(1).map(_WC_LBS)
    key = long.set_index(["fighter_id", "fight_id"])["prev_lbs"]
    a = pd.Series(list(zip(mat["fighter_a_id"], mat["fight_id"]))).map(key)
    b = pd.Series(list(zip(mat["fighter_b_id"], mat["fight_id"]))).map(key)
    mat["prev_weight_diff_lbs"] = (a - b).to_numpy(dtype=float)
    return mat


def _load_odds() -> pd.DataFrame:
    """Pre-start Vegas odds from the live archive (read-only)."""
    from sqlalchemy import text
    from db.database import engine
    with engine.connect() as c:
        c.execute(text("SET TRANSACTION READ ONLY"))
        return pd.read_sql(text("""
            SELECT fight_id, fighter_a_id, fighter_b_id, actual_winner_id,
                   implied_prob_a, implied_prob_b, is_correct AS live_correct
            FROM scored_predictions
            WHERE prediction_source = 'pre_fight_archive'
        """), c)


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    ph = k / n
    d = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / d
    h = z * np.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def auc(y: np.ndarray, p: np.ndarray) -> float:
    """ROC-AUC scored from both corners' perspectives, so the A/B
    orientation of a row cannot move it."""
    y = np.r_[y, 1 - y]
    p = np.r_[p, 1 - p]
    n1 = y.sum()
    n0 = len(y) - n1
    r = rankdata(p)
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def summarize(y: np.ndarray, p: np.ndarray) -> dict:
    ok = ((p >= 0.5) == y).astype(int)
    lo, hi = wilson(int(ok.sum()), len(ok))
    return {
        "n": int(len(y)), "correct": int(ok.sum()),
        "accuracy": float(ok.mean()), "acc_lo": lo, "acc_hi": hi,
        "brier": float(((p - y) ** 2).mean()),
        "auc": auc(y, p),
        "ece": _expected_calibration_error(p, y),
    }


def bootstrap(y, p, fn, reps=2000, seed=0):
    rng = np.random.default_rng(seed)
    vals = [fn(y[i], p[i]) for i in (rng.integers(0, len(y), len(y)) for _ in range(reps))]
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


# --------------------------------------------------------------------------
# Models
# --------------------------------------------------------------------------

def _features(train: pd.DataFrame, drop=(), add=()) -> list[str]:
    exclude = set(META) - set(add)
    exclude |= set(drop)
    return select_features(train, exclude=frozenset(exclude))["feature_names"]


def _fit(name: str, feats: list[str], train: pd.DataFrame, val: pd.DataFrame | None = None):
    pipe, _ = _candidate_models(feats, CATEGORICAL)[name]
    cols = feats + CATEGORICAL
    X_val = val[cols] if val is not None else None
    y_val = val["fighter_a_wins"] if val is not None else None
    return _fit_pipeline(name, pipe, train[cols], train["fighter_a_wins"], X_val, y_val), cols


def _proba(model_cols, df: pd.DataFrame) -> np.ndarray:
    model, cols = model_cols
    return model.predict_proba(df[cols])[:, 1]


def _platt(model_cols, cal: pd.DataFrame):
    raw = _proba(model_cols, cal)
    logit = np.log(np.clip(raw, 1e-6, 1 - 1e-6) / np.clip(1 - raw, 1e-6, 1))
    return LogisticRegression().fit(logit.reshape(-1, 1), cal["fighter_a_wins"])


def _platt_proba(model_cols, scaler, df) -> np.ndarray:
    raw = _proba(model_cols, df)
    logit = np.log(np.clip(raw, 1e-6, 1 - 1e-6) / np.clip(1 - raw, 1e-6, 1))
    return scaler.predict_proba(logit.reshape(-1, 1))[:, 1]


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def run(out_dir: Path, matrix: Path | None, start: str) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    mat = _add_prev_weight(_load_matrix(matrix, out_dir))
    nd = mat[mat["has_debutant"] == 0].reset_index(drop=True)
    logger.info("matrix: %d fights, %d without a debutant", len(mat), len(nd))

    # Stale split: the first 70% of non-debut fights, as train.py does today.
    stale_train = nd.iloc[: int(len(nd) * STALE_TRAIN_FRACTION)]
    stale_end = stale_train["event_date"].max()
    shipped = json.loads(SEL_PATH.read_text())["feature_names"]
    stale_fixed = _fit("logistic_regression", shipped, stale_train)
    stale_insplit = _fit("logistic_regression", _features(stale_train), stale_train)

    starts = pd.date_range(start, mat["event_date"].max(), freq="QS")
    preds = []
    for b_start in starts:
        b_end = b_start + pd.offsets.QuarterBegin(startingMonth=1)
        slice_start = b_start - pd.DateOffset(months=SLICE_MONTHS)
        block_all = mat[(mat.event_date >= b_start) & (mat.event_date < b_end)]
        if block_all.empty:
            continue
        block = block_all[block_all.has_debutant == 0]
        before = nd[nd.event_date < b_start]
        pre_slice = nd[nd.event_date < slice_start]
        cal = nd[(nd.event_date >= slice_start) & (nd.event_date < b_start)]
        logger.info("block %s: %d fights (%d with a debutant), train %d",
                    b_start.date(), len(block_all), len(block_all) - len(block), len(before))

        f_before = _features(before)
        f_pre = _features(pre_slice)
        p = {
            "stale_fixed":   _proba(stale_fixed, block),
            "stale_insplit": _proba(stale_insplit, block),
            "wf_lr":         _proba(_fit("logistic_regression", f_before, before), block),
            "wf_rf":         _proba(_fit("random_forest", f_before, before), block),
            "wf_xgb":        _proba(_fit("xgboost", f_pre, pre_slice, cal), block),
            "wf_lr_noweight": _proba(_fit(
                "logistic_regression", _features(before, drop=["weight_diff_lbs"]), before), block),
            "wf_lr_prevweight": _proba(_fit(
                "logistic_regression",
                _features(before, drop=["weight_diff_lbs"], add=["prev_weight_diff_lbs"]),
                before), block),
        }
        lr_pre = _fit("logistic_regression", f_pre, pre_slice)
        p["wf_lr_platt"] = _platt_proba(lr_pre, _platt(lr_pre, cal), block)

        rows = block[["fight_id", "event_date", "fighter_a_id", "fighter_b_id", "fighter_a_wins"]].copy()
        rows["has_debutant"] = 0
        for k, v in p.items():
            rows[k] = v

        all_before = mat[mat.event_date < b_start]
        wd = _fit("logistic_regression", _features(all_before, add=["diff_debut"]), all_before)
        deb = block_all[["fight_id", "event_date", "fighter_a_id", "fighter_b_id",
                         "fighter_a_wins", "has_debutant"]].copy()
        deb["wf_lr_debuts"] = _proba(wd, block_all)
        rows = deb.merge(rows.drop(columns=["event_date", "fighter_a_id", "fighter_b_id",
                                            "fighter_a_wins", "has_debutant"]),
                         on="fight_id", how="left")
        rows["block"] = f"{b_start.year}Q{(b_start.month - 1) // 3 + 1}"
        preds.append(rows)

    pr = pd.concat(preds, ignore_index=True)
    pr.to_parquet(out_dir / "walk_forward_predictions.parquet", index=False)
    result = _report(pr, _load_odds(), stale_end)
    (out_dir / "walk_forward_results.json").write_text(json.dumps(result, indent=2, default=str))
    return result


CONFIGS = ["stale_fixed", "stale_insplit", "wf_lr", "wf_lr_platt", "wf_rf", "wf_xgb",
           "wf_lr_noweight", "wf_lr_prevweight"]


def _report(pr: pd.DataFrame, odds: pd.DataFrame, stale_end) -> dict:
    nd = pr[pr.has_debutant == 0]
    y = nd["fighter_a_wins"].to_numpy()

    # Vegas favourite, orientation matched by fighter id.
    o = odds.dropna(subset=["implied_prob_a", "implied_prob_b", "actual_winner_id"])
    o = o[o.implied_prob_a != o.implied_prob_b]
    o = o.assign(fav=np.where(o.implied_prob_a > o.implied_prob_b, o.fighter_a_id, o.fighter_b_id))
    o = o.assign(vegas_ok=(o.fav == o.actual_winner_id).astype(int))

    out = {"stale_train_end": str(pd.Timestamp(stale_end).date()), "blocks": [], "pooled": {}}
    for blk, g in nd.groupby("block"):
        row = {"block": blk}
        for c in CONFIGS:
            row[c] = summarize(g.fighter_a_wins.to_numpy(), g[c].to_numpy())
        j = g.merge(o[["fight_id", "vegas_ok"]], on="fight_id")
        if len(j):
            row["odds_n"] = len(j)
            row["vegas_acc"] = float(j.vegas_ok.mean())
            row["wf_lr_acc_on_odds"] = float(((j.wf_lr >= .5) == j.fighter_a_wins).mean())
            row["stale_acc_on_odds"] = float(((j.stale_fixed >= .5) == j.fighter_a_wins).mean())
        out["blocks"].append(row)

    for c in CONFIGS:
        p = nd[c].to_numpy()
        s = summarize(y, p)
        s["brier_ci"] = bootstrap(y, p, lambda a, b: float(((b - a) ** 2).mean()))
        s["auc_ci"] = bootstrap(y, p, auc)
        out["pooled"][c] = s

    # Paired: walk-forward LR vs stale, same fights.
    a_ok = ((nd.wf_lr >= .5) == nd.fighter_a_wins).to_numpy()
    s_ok = ((nd.stale_fixed >= .5) == nd.fighter_a_wins).to_numpy()
    b, c = int((a_ok & ~s_ok).sum()), int((~a_ok & s_ok).sum())
    d_brier = ((nd.wf_lr - y) ** 2 - (nd.stale_fixed - y) ** 2).to_numpy()
    rng = np.random.default_rng(1)
    boots = [d_brier[rng.integers(0, len(d_brier), len(d_brier))].mean() for _ in range(2000)]
    out["paired_wf_vs_stale"] = {
        "wf_right_stale_wrong": b, "wf_wrong_stale_right": c,
        "mcnemar_p": float(binomtest(b, b + c).pvalue) if b + c else None,
        "brier_diff": float(d_brier.mean()),
        "brier_diff_ci": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))],
    }

    # Trend: slope of correctness and Brier per year, bootstrap CI.
    t = ((nd.event_date - nd.event_date.min()).dt.days / 365.25).to_numpy()
    out["trend_per_year"] = {}
    for cname in ("stale_fixed", "wf_lr"):
        ok = ((nd[cname] >= .5) == nd.fighter_a_wins).to_numpy().astype(float)
        br = ((nd[cname] - y) ** 2).to_numpy()
        res = {}
        for lab, v in (("accuracy", ok), ("brier", br)):
            slope = float(np.polyfit(t, v, 1)[0])
            sl = []
            for _ in range(2000):
                i = rng.integers(0, len(t), len(t))
                sl.append(np.polyfit(t[i], v[i], 1)[0])
            res[lab] = {"slope": slope, "ci": [float(np.percentile(sl, 2.5)), float(np.percentile(sl, 97.5))]}
        out["trend_per_year"][cname] = res

    # Against the live record, on the fights that have a live pick.
    lv = nd.merge(odds[["fight_id", "live_correct"]].dropna(), on="fight_id")
    if len(lv):
        w_ok = ((lv.wf_lr >= .5) == lv.fighter_a_wins).to_numpy()
        l_ok = lv.live_correct.astype(bool).to_numpy()
        b, c = int((w_ok & ~l_ok).sum()), int((~w_ok & l_ok).sum())
        out["vs_live"] = {
            "n": len(lv), "wf_lr_acc": float(w_ok.mean()), "live_acc": float(l_ok.mean()),
            "stale_acc": float(((lv.stale_fixed >= .5) == lv.fighter_a_wins).mean()),
            "wf_right_live_wrong": b, "wf_wrong_live_right": c,
            "mcnemar_p": float(binomtest(b, b + c).pvalue) if b + c else None,
        }

    # Debuts: the debut-aware model on all fights, and on the debut slice.
    for lab, g in (("all_fights", pr), ("debut_fights", pr[pr.has_debutant == 1]),
                   ("non_debut_fights", nd)):
        out.setdefault("debuts", {})[lab] = summarize(
            g.fighter_a_wins.to_numpy(), g.wf_lr_debuts.to_numpy())
    return out


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--matrix", type=Path, default=None)
    ap.add_argument("--start", default="2024-07-01")
    a = ap.parse_args()
    run(a.out_dir, a.matrix, a.start)


if __name__ == "__main__":
    main()
