"""
GET /upcoming/bouts, checked against the live database.

The odds calculator on the Upcoming page lists these bouts in its dropdown,
so they must be exactly the predicted bouts that the page's event cards show,
in card order, with the same odds and win chances.

Run from backend/:
    pytest tests/test_upcoming_bouts.py -v
"""

import os
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api.main import app


def test_bouts_are_exactly_the_predicted_bouts_on_the_upcoming_cards():
    client = TestClient(app)
    bouts = client.get("/api/v1/upcoming/bouts")
    assert bouts.status_code == 200

    expected = []
    for event in client.get("/api/v1/upcoming/events").json()["data"]:
        card = client.get(f"/api/v1/upcoming/events/{event['id']}").json()
        for f in card["fights"]:
            p = f["prediction"]
            if p is None or p["win_prob_a"] is None or p["win_prob_b"] is None:
                continue
            expected.append({
                "id": f["id"],
                "event_id": event["id"],
                "event_name": event["event_name"],
                "fighter_a_name": f["fighter_a_name"],
                "fighter_b_name": f["fighter_b_name"],
                "fighter_a_last": f["fighter_a_last"],
                "fighter_b_last": f["fighter_b_last"],
                "odds_a": f["odds_a"],
                "odds_b": f["odds_b"],
                "win_prob_a": p["win_prob_a"],
                "win_prob_b": p["win_prob_b"],
            })

    assert expected, "no predicted upcoming bouts to compare"
    assert bouts.json()["data"] == expected
