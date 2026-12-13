"""
Vegas odds on the scorecard's fight rows, checked against the live database.

Each fight row carries the moneyline the scorecard is allowed to show: the
line from scored_predictions, which blanks any line captured after the fight's
card section started. A fight whose live prediction was written after the
start is listed without a pick, and follows the same odds rule.

Run from backend/:
    pytest tests/test_past_prediction_odds.py -v
"""

import os
import sys

from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api.main import app
from db.database import engine

client = TestClient(app)


def _shown_odds() -> dict[str, tuple[int | None, int | None]]:
    """The odds each fight may show, from the row the scorecard lists for it."""
    with engine.connect() as c:
        rows = c.execute(text("""
            SELECT DISTINCT ON (fight_id) fight_id, odds_a, odds_b
            FROM scored_predictions
            ORDER BY fight_id,
                     CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
        """)).fetchall()
        late = c.execute(text("""
            SELECT fight_id,
                   CASE WHEN odds_after_start IS FALSE THEN odds_a END,
                   CASE WHEN odds_after_start IS FALSE THEN odds_b END
            FROM past_predictions
            WHERE prediction_source = 'pre_fight_archive' AND prediction_after_start
        """)).fetchall()
    shown = {fid: (a, b) for fid, a, b in rows}
    shown.update({fid: (a, b) for fid, a, b in late})
    return shown


def test_event_rows_show_the_scored_odds():
    shown = _shown_odds()
    events = client.get("/api/v1/past-predictions/events", params={"page_size": 5}).json()["data"]
    assert events
    with_odds = 0
    for e in events:
        detail = client.get(f"/api/v1/past-predictions/events/{e['event_id']}").json()
        for f in detail["fights"]:
            assert (f["odds_a"], f["odds_b"]) == shown[f["fight_id"]], f["fight_id"]
            with_odds += f["odds_a"] is not None
    # The five newest events are live cards with odds; none showing would mean the columns were dropped.
    assert with_odds > 0


def test_fight_search_and_single_fight_show_the_same_odds():
    shown = _shown_odds()
    rows = client.get("/api/v1/past-predictions/fights", params={"page_size": 20}).json()["data"]
    assert rows
    for f in rows:
        assert (f["odds_a"], f["odds_b"]) == shown[f["fight_id"]]
    one = client.get(f"/api/v1/past-predictions/fights/{rows[0]['fight_id']}").json()
    assert (one["odds_a"], one["odds_b"]) == shown[rows[0]["fight_id"]]


def test_late_prediction_rows_never_show_a_line_captured_after_the_start():
    with engine.connect() as c:
        late = c.execute(text("""
            SELECT event_id, fight_id FROM past_predictions
            WHERE prediction_source = 'pre_fight_archive' AND prediction_after_start AND odds_after_start
            LIMIT 1
        """)).fetchone()
    if late is None:
        return  # no such fight in the data today; the rule is still checked above
    detail = client.get(f"/api/v1/past-predictions/events/{late.event_id}").json()
    row = next(f for f in detail["fights"] if f["fight_id"] == late.fight_id)
    assert row["odds_a"] is None and row["odds_b"] is None
