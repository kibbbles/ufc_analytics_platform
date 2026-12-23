"""The weekly retrain scores its recipe on held-out months, then ships a model
refit on every fight (ml/train.py, _holdout_and_refit)."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from features import selection  # noqa: E402
from ml import train  # noqa: E402


def _matrix(n=900, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2020-01-01", "2026-12-12", periods=n)
    signal = rng.normal(size=n)
    return pd.DataFrame({
        "fight_id": [f"f{i}" for i in range(n)],
        "fighter_a_id": "a", "fighter_b_id": "b",
        "event_date": dates,
        "method": "KO/TKO",
        "weight_class": "Lightweight",
        "diff_signal": signal,
        "diff_noise": rng.normal(size=n),
        "fighter_a_wins": (signal + rng.normal(scale=0.8, size=n) > 0).astype(int),
    })


def test_holdout_is_the_newest_months_and_the_shipped_model_sees_every_fight():
    df = _matrix()
    out = train._holdout_and_refit(df, ["diff_signal", "diff_noise"], ["weight_class"])

    newest = df["event_date"].max()
    start = pd.Timestamp(out["date_range"][0])
    assert newest - pd.DateOffset(months=train.HOLDOUT_MONTHS) < start
    assert pd.Timestamp(out["trained_through"]) < start
    assert out["n"] == int((df["event_date"] > newest - pd.DateOffset(months=train.HOLDOUT_MONTHS)).sum())
    assert len(out["X_hold"]) == out["n"]

    # Shipped model: fit on every row, so refitting on all rows reproduces it.
    shipped = out["shipped"]
    ref, _ = train._candidate_models(["diff_signal", "diff_noise"], ["weight_class"])["logistic_regression"]
    ref.fit(df[["diff_signal", "diff_noise", "weight_class"]], df["fighter_a_wins"])
    X = df[["diff_signal", "diff_noise", "weight_class"]]
    np.testing.assert_allclose(shipped.predict_proba(X), ref.predict_proba(X))


def test_holdout_outcomes_do_not_reach_the_holdout_model():
    """Scrambling the held-out outcomes cannot change the holdout model's
    probabilities, only its score: they take no part in fitting or selection."""
    df = _matrix()
    hold = df["event_date"] > df["event_date"].max() - pd.DateOffset(months=train.HOLDOUT_MONTHS)
    scrambled = df.copy()
    scrambled.loc[hold, "fighter_a_wins"] = 1 - scrambled.loc[hold, "fighter_a_wins"]

    a = train._holdout_and_refit(df, ["diff_signal"], ["weight_class"])
    b = train._holdout_and_refit(scrambled, ["diff_signal"], ["weight_class"])
    assert a["n_features"] == b["n_features"]
    assert a["auc"] == pytest.approx(1 - b["auc"], abs=1e-9)


def test_select_features_writes_nothing(tmp_path, monkeypatch):
    target = tmp_path / "selected_features.json"
    monkeypatch.setattr(selection, "OUTPUT_PATH", target)
    result = selection.select_features(_matrix())
    assert not target.exists()
    assert "diff_signal" in result["feature_names"]
    json.dumps(result)


def test_scorecard_window_does_not_follow_the_model(monkeypatch, tmp_path):
    from api.v1.endpoints import past_predictions as pp
    fake = tmp_path / "metrics.json"
    fake.write_text(json.dumps({"test_date_range": ["2026-06-12", "2026-12-12"]}))
    monkeypatch.setattr(pp, "_METRICS_PATH", fake)
    assert pp._test_date_from() == pp.SCORECARD_FROM == "2024-08-24"
