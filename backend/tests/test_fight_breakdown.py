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


def test_a_past_bout_is_profiled_from_fights_before_it_only():
    with engine.connect() as conn:
        fights, _ = sp._load(conn)
        # A fighter whose whole career is at one weight, and their sixth fight:
        # five fights before it, all at that weight.
        g = fights.groupby("fighter_id")
        one_weight = g["weight_class"].nunique()
        many = g.size()
        f = next(fid for fid in one_weight[one_weight == 1].index
                 if many[fid] >= 8 and fights.loc[fights["fighter_id"] == fid, "d"].min() >= pd.Timestamp("2015-01-01").date())
        own = fights[fights["fighter_id"] == f].sort_values("d")
        sixth = own.iloc[5]
        before = own[own["d"] < sixth["d"]]

        result = sp.style_profile(conn, sixth["weight_class"], (f, None), as_of=sixth["d"])
        today = sp.style_profile(conn, sixth["weight_class"], (f, None))

    assert result is not None and today is not None
    assert result["fights_at_weight_a"] == len(before) == 5
    axes = {a["key"]: a for a in result["axes"]}
    assert axes["experience"]["value_a"] == "5"
    finish_rate = before["finish"].mean()
    assert axes["finishing"]["value_a"] == f"{finish_rate * 100:.0f}%"
    # Today's profile counts the later fights too, so the two must differ.
    assert today["fights_at_weight_a"] == len(own) > result["fights_at_weight_a"]


def _assert_adds_up(e, ref):
    assert math.isclose(sum(i["value"] for i in e["items"]), e["total"], abs_tol=1e-9), ref
    # Averaging probabilities rather than logits moves the result a little at
    # the extremes; the sum must still land on the published number.
    assert abs(1 / (1 + math.exp(-e["total"])) - e["win_prob_a"]) < 0.02, (ref, e["total"], e["win_prob_a"])
    assert all(i["value"] == 0 for i in e["items"] if i["imputed"]), ref


def test_upcoming_reasons_add_up_to_the_published_prediction():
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
                assert body["explanation_note"], body
                continue
            explained += 1
            _assert_adds_up(e, fid)
    assert explained > 0, "no current prediction could be explained"


def test_stored_reasons_belong_to_the_model_that_made_the_prediction():
    # Every live prediction that records its model (win_loss_v1@<fingerprint>)
    # must carry that model's reasons, and they must add up to its probability.
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT fight_id, model_version, win_prob_a, explanation_json, explanation_status
            FROM past_predictions
            WHERE prediction_source = 'pre_fight_archive' AND model_version LIKE '%@%'
              AND features_json IS NOT NULL""")).mappings().all()
    assert len(rows) >= 100, f"only {len(rows)} fingerprinted predictions"
    for r in rows:
        assert r["explanation_status"] == "exact", (r["fight_id"], r["explanation_status"])
        assert r["explanation_json"]["model"] == r["model_version"].split("@", 1)[1], r["fight_id"]
        _assert_adds_up({**r["explanation_json"], "win_prob_a": r["win_prob_a"]}, r["fight_id"])


def test_past_breakdown_uses_the_pick_shown_and_only_earlier_fights():
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT DISTINCT ON (s.fight_id) s.fight_id, s.event_date, s.weight_class,
                   s.fighter_a_id, s.win_prob_a
            FROM scored_predictions s JOIN past_predictions p ON p.id = s.id
            WHERE s.prediction_source = 'pre_fight_archive' AND p.explanation_status = 'exact'
            ORDER BY s.fight_id, s.event_date DESC LIMIT 1""")).mappings().first()
        before = conn.execute(text("""
            SELECT COUNT(*) FROM fight_results fr JOIN event_details e ON e.id = fr.event_id
            WHERE (fr.fighter_id = :f OR fr.opponent_id = :f)
              AND fr.weight_class = :wc AND e.date_proper < :d"""),
            {"f": row["fighter_a_id"], "wc": row["weight_class"], "d": row["event_date"]}).scalar()
    assert row is not None, "no explained past prediction"

    with TestClient(app) as client:
        body = client.get(f"/api/v1/past-predictions/fights/{row['fight_id']}/breakdown").json()
        shown = client.get(f"/api/v1/past-predictions/fights/{row['fight_id']}").json()

    e = body["explanation"]
    assert e is not None, body["explanation_note"]
    assert e["win_prob_a"] == shown["win_prob_a"] == row["win_prob_a"]
    _assert_adds_up(e, row["fight_id"])
    if body["style"] is not None:
        # Fights at this weight before the bout date, not counting the bout.
        assert body["style"]["fights_at_weight_a"] == before, (body["style"], before)


def test_past_breakdown_says_why_a_pick_has_no_reasons():
    with engine.connect() as conn:
        fid = conn.execute(text("""
            SELECT s.fight_id FROM scored_predictions s JOIN past_predictions p ON p.id = s.id
            WHERE p.explanation_status = 'nonlinear_model'
              AND NOT EXISTS (SELECT 1 FROM scored_predictions o WHERE o.fight_id = s.fight_id
                              AND o.prediction_source = 'pre_fight_archive'
                              AND s.prediction_source <> 'pre_fight_archive')
            LIMIT 1""")).scalar()
    with TestClient(app) as client:
        body = client.get(f"/api/v1/past-predictions/fights/{fid}/breakdown").json()
    assert body["explanation"] is None
    assert "not linear" in body["explanation_note"], body
