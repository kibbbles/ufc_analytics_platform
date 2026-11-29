"""
Fight detail breakdown, checked against the live database.

Two independent references:
- The style axes are recomputed by this repo from fight_stats. UFCStats
  publishes its own career numbers (fighter_tott.slpm, str_def, td_avg,
  td_def), scraped separately, so for fighters who have only ever fought at
  one weight the two must agree.
- The model reasons must add up to the published probability, which was
  written by compute_predictions.py, not by ml/explain.py.

Run from backend/:
    pytest tests/test_fight_breakdown.py -v
"""

import math
import os
import sys

import pandas as pd
from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analytics import style_profile as sp
from api.main import app
from db.database import engine


def _pct(s):
    return float(s.rstrip("%")) / 100 if s and s.endswith("%") else None


def test_style_axes_match_ufcstats_career_numbers():
    with engine.connect() as conn:
        fights, reach = sp._load(conn)
        ufc = pd.read_sql(text(
            "SELECT fighter_id, slpm, str_def, td_avg, td_def FROM fighter_tott "
            "WHERE fighter_id IS NOT NULL AND slpm IS NOT NULL"), conn).drop_duplicates("fighter_id").set_index("fighter_id")

    # Fighters whose whole UFC career is at one weight, with enough fights to
    # settle, who debuted after the stats era began.
    g = fights.groupby("fighter_id")
    classes, counts, first = g["weight_class"].nunique(), g.size(), g["d"].min()
    sample = [f for f in classes[classes == 1].index
              if counts[f] >= 6 and str(first[f]) >= "2010-01-01" and f in ufc.index]
    by_class = fights[fights["fighter_id"].isin(sample)].groupby("fighter_id")["weight_class"].first()

    rows = []
    for wc, ids in by_class.groupby(by_class):
        prof = sp._profiles(fights, reach, wc)
        for f in ids.index:
            u = ufc.loc[f]
            rows.append({
                "slpm": abs(prof.loc[f, "striking_offense"] - float(u.slpm)),
                "str_def": abs(prof.loc[f, "striking_defense"] - _pct(u.str_def)) if _pct(u.str_def) is not None else None,
                "td_avg": abs(prof.loc[f, "grappling_offense"] - float(u.td_avg)),
            })
    diffs = pd.DataFrame(rows)
    assert len(diffs) >= 300, f"only {len(diffs)} fighters to compare"
    # Where both sides count the same fights they agree to rounding (median gap
    # about 0.005), so a wrong formula - minutes vs seconds, a double-counted
    # round, swapped fighters - moves the median. The tail is the reference,
    # not the formula: UFCStats careers also count WEC, Strikeforce and PRIDE
    # fights, its career numbers here come from a one-off scrape that misses
    # later fights, and a few fight_results rows carry a wrong stoppage time
    # (2026-11-29: Lee vs. Amil, 42 sig. strikes in a 1:05 round).
    assert diffs["slpm"].median() <= 0.02, diffs["slpm"].describe()
    assert diffs["str_def"].dropna().median() <= 0.01, diffs["str_def"].describe()
    assert diffs["td_avg"].median() <= 0.02, diffs["td_avg"].describe()
    assert (diffs["slpm"] <= 0.25).mean() >= 0.8, diffs["slpm"].describe()
    assert (diffs["str_def"].dropna() <= 0.04).mean() >= 0.8, diffs["str_def"].describe()
    assert (diffs["td_avg"] <= 0.25).mean() >= 0.8, diffs["td_avg"].describe()


def test_a_fighter_new_to_the_weight_is_not_ranked():
    with engine.connect() as conn:
        fights, reach = sp._load(conn)
        # Someone with fights at one weight only, asked about another weight.
        counts = fights.groupby(["fighter_id", "weight_class"]).size().reset_index(name="n")
        f, wc = counts[counts["n"] >= 5].iloc[0][["fighter_id", "weight_class"]]
        other = "Heavyweight" if wc != "Heavyweight" else "Flyweight"
        if ((counts["fighter_id"] == f) & (counts["weight_class"] == other)).any():
            other = "Women's Strawweight"
        result = sp.style_profile(conn, other, (f, None))

    assert result is not None
    assert result["note_a"] == f"UFC debut at {other.lower()}"
    assert all(a["pct_a"] is None and a["value_a"] is None for a in result["axes"])
    assert result["note_b"] == "Not in the fight database yet"


def test_model_reasons_add_up_to_the_published_prediction():
    with engine.connect() as conn:
        ids = [r[0] for r in conn.execute(text("""
            SELECT uf.id FROM upcoming_fights uf JOIN upcoming_predictions up ON up.fight_id = uf.id
            WHERE up.win_prob_a IS NOT NULL AND (uf.archived IS NULL OR uf.archived = FALSE)"""))]
    assert ids, "no upcoming predictions to explain"

    explained = 0
    with TestClient(app) as client:
        for fid in ids:
            body = client.get(f"/api/v1/upcoming/fights/{fid}/breakdown").json()
            e = body["explanation"]
            if e is None:
                # Only a prediction from an earlier model may go unexplained.
                assert "earlier version" in body["explanation_note"], body
                continue
            explained += 1
            assert math.isclose(sum(i["value"] for i in e["items"]), e["total"], abs_tol=1e-9)
            # Averaging probabilities rather than logits moves the result a little
            # at the extremes; the sum must still land on the published number.
            assert abs(1 / (1 + math.exp(-e["total"])) - e["win_prob_a"]) < 0.02, (fid, e["total"], e["win_prob_a"])
            assert all(i["value"] == 0 for i in e["items"] if i["imputed"])
    assert explained > 0, "no current prediction could be explained"
