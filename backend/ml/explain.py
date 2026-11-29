"""ml/explain.py - Why the logistic-regression model leans toward a fighter.

The deployed win model is a logistic regression on standardized inputs, and
predictor.predict() averages it over both fighter orders. For that averaged
model each input's share of the log-odds is exact and additive:

    contribution_i = coef_i * (z_i(A as fighter_a) - z_i(B as fighter_a)) / 2

where z is the fitted preprocessor's output. The intercept and the weight-class
column are identical in both orders and cancel, and so does any input the
imputer filled (it gets the same median both ways). For a diff_* input this
reduces to coef_i * value_i / scale_i: the weight times the gap between the two
fighters, measured from an even matchup.

The contributions sum to (logit_ab - logit_ba) / 2. The published probability
averages the two probabilities rather than the two logits, so it can differ
from sigmoid(sum) in the third decimal; the page shows both, never one dressed
as the other.

Positive contributions favor fighter A.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from ml.predictor import perspective_rows

# Plain-English name and display group for each model input. Feature selection
# can add an input this table does not know; it is shown under "Other" with
# its raw name rather than dropped, so the bars still add up.
FEATURE_INFO: dict[str, tuple[str, str]] = {
    "diff_strength_of_schedule":   ("Opposition", "Strength of schedule"),
    "diff_avg_opponent_losses":    ("Opposition", "Opponents' average losses"),
    "diff_age_at_fight":           ("Age", "Age at fight"),
    "diff_career_length_days":     ("Experience", "Career length"),
    "diff_days_in_weight_class":   ("Experience", "Time at this weight"),
    "diff_days_since_last_fight":  ("Experience", "Layoff"),
    "win_streak_diff":             ("Form", "Win streak"),
    "loss_streak_diff":            ("Form", "Loss streak"),
    "win_rate_diff":               ("Form", "Win rate"),
    "diff_roll3_sig_str_landed":   ("Striking offense", "Sig. strikes landed, last 3"),
    "diff_roll5_sig_str_landed":   ("Striking offense", "Sig. strikes landed, last 5"),
    "diff_roll3_total_str_landed": ("Striking offense", "Strikes landed, last 3"),
    "diff_roll7_total_str_landed": ("Striking offense", "Strikes landed, last 7"),
    "diff_roll5_total_str_att":    ("Striking offense", "Strikes thrown, last 5"),
    "diff_roll7_sig_str_att":      ("Striking offense", "Sig. strikes thrown, last 7"),
    "diff_roll7_sig_str_pct":      ("Striking offense", "Sig. strike accuracy, last 7"),
    "diff_ewa_sig_str_pct":        ("Striking offense", "Recent sig. strike accuracy"),
    "diff_aggression_score":       ("Striking offense", "Aggression score"),
    "diff_sapm":                   ("Striking defense", "Strikes absorbed per min"),
    "diff_defense_score":          ("Striking defense", "Defense score"),
    "diff_roll5_td_att":           ("Grappling", "Takedowns tried, last 5"),
    "diff_roll7_td_landed":        ("Grappling", "Takedowns landed, last 7"),
    "diff_roll3_ctrl_s":           ("Grappling", "Control time, last 3"),
    "diff_roll7_ctrl_s":           ("Grappling", "Control time, last 7"),
    "diff_career_avg_ctrl_s":      ("Grappling", "Career control time"),
    "diff_career_avg_td_pct":      ("Grappling", "Career takedown accuracy"),
    "diff_career_avg_td_attempted": ("Grappling", "Career takedowns tried"),
    "diff_roll5_td_pct":           ("Grappling", "Takedown accuracy, last 5"),
    "diff_grappling_ratio":        ("Grappling", "Grappling share of offense"),
    "diff_td_def_rate":            ("Grappling", "Takedown defense"),
    "diff_career_avg_kd":          ("Finishing", "Career knockdowns"),
    "diff_ewa_kd":                 ("Finishing", "Recent knockdowns"),
    "diff_finish_rate":            ("Finishing", "Finish rate"),
    "diff_ko_rate":                ("Finishing", "KO rate"),
    "diff_decision_rate":          ("Finishing", "Decision rate"),
    "height_diff_inches":          ("Physical", "Height"),
    "reach_diff_inches":           ("Physical", "Reach"),
    "weight_diff_lbs":             ("Physical", "Weight"),
}


def explain(store: Any, feat: dict, sel: dict) -> dict | None:
    """Per-input log-odds contributions toward fighter A, or None.

    None when the deployed win model is not a fitted linear pipeline: only a
    linear model's contributions add up exactly, and an approximation would be
    shown as if it were the model's own arithmetic.
    """
    pipe = getattr(store, "win_pipeline", None)
    if pipe is None or not hasattr(pipe, "named_steps"):
        return None
    pre = pipe.named_steps.get("pre")
    clf = pipe.named_steps.get("clf")
    if pre is None or clf is None or not hasattr(clf, "coef_"):
        return None

    classes = list(clf.classes_)
    # coef_ points toward classes_[1]; flip it if that is not "A wins".
    sign = 1.0 if classes[-1] == 1 else -1.0

    row_ab, row_ba = perspective_rows(feat, sel)
    z_ab = np.asarray(pre.transform(row_ab))[0]
    z_ba = np.asarray(pre.transform(row_ba))[0]
    coef = sign * np.asarray(clf.coef_)[0]
    contrib = coef * (z_ab - z_ba) / 2.0

    names = [n.split("__", 1)[-1] for n in pre.get_feature_names_out()]
    items = []
    for name, value in zip(names, contrib):
        if name in sel["categorical_features"]:
            continue  # identical in both orders; always exactly 0
        group, label = FEATURE_INFO.get(name, ("Other", name))
        items.append({
            "feature": name,
            "label": label,
            "group": group,
            "value": float(value),
            "imputed": feat.get(name) is None,
        })
    items.sort(key=lambda i: -abs(i["value"]))
    return {"items": items, "total": float(contrib.sum())}


def stored_explanation(store: Any, feat: dict, sel: dict) -> tuple[dict | None, str]:
    """(explanation_json, explanation_status) to store with a prediction.

    Called by whatever writes the prediction, with the same store and selection
    that produced it, so the stored reasons belong to that prediction's model
    even after the next retrain. See db/migrations/015_prediction_explanations.sql.
    """
    result = explain(store, feat, sel)
    if result is None:
        return None, "nonlinear_model"
    return {"model": getattr(store, "fingerprint", "unknown"), **result}, "exact"
