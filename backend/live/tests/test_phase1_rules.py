"""Phase 1 rules on hand-made polls: the reveal gate, corrections, a result that
drops out of the feed, the fallback window and shadow mode."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from core.config import settings
from live import poller, sources
from live.reconcile import OurBout, diff, reconcile
from live.sources import EspnBout, UfcBout

T0 = datetime(2026, 12, 12, 23, 0, tzinfo=timezone.utc)
OURS = [OurBout("F1", "Charles Oliveira", "Diego Lopes", 0)]
WAIT = timedelta(seconds=180)


def ufc(status="in_progress", outcomes=(None, None), method=None, end_round=None, end_time=None, raw="Live"):
    return UfcBout(fight_id=7001, order=1, segment="Main", segment_start=None,
                   name_a="Charles Oliveira", name_b="Diego Lopes", last_a="Oliveira", last_b="Lopes",
                   raw_status=raw, status=status, outcome_a=outcomes[0], outcome_b=outcomes[1],
                   method=method, end_round=end_round, end_time=end_time)


def espn(winner_a: bool, winner_b: bool, posted=True):
    return EspnBout(comp_id="1", name_a="Charles Oliveira", name_b="Diego Lopes",
                    state="post" if posted else "in", status_name="STATUS_FINAL" if posted else "STATUS_IN_PROGRESS",
                    winner_a=winner_a, winner_b=winner_b)


def poll(bout, espn_bouts, previous, minutes):
    return reconcile(OURS, [bout], espn_bouts, previous, T0 + timedelta(minutes=minutes), espn_wait=WAIT)


# --- the reveal gate (sources.parse_ufc) ------------------------------------

def feed(status: str, with_result: bool) -> dict:
    fighters = [{"Name": {"FirstName": "Charles", "LastName": "Oliveira"},
                 "Outcome": {"Outcome": "Win" if with_result else None}},
                {"Name": {"FirstName": "Diego", "LastName": "Lopes"},
                 "Outcome": {"Outcome": "Loss" if with_result else None}}]
    result = {"Method": "Submission", "EndingRound": 2, "EndingTime": "3:12"} if with_result else {"Method": None}
    return {"LiveEventDetail": {"FightCard": [{"FightId": 7001, "FightOrder": 1, "Status": status,
                                                "Fighters": fighters, "Result": result}]}}


@pytest.mark.parametrize("raw", ["Live", "Over"])
def test_result_gate_shows_a_complete_result_whatever_the_status(raw):
    (b,), *_ = sources.parse_ufc(feed(raw, True), gate="result")
    assert (b.status, b.outcome_a, b.method, b.end_round) == ("final", "Win", "Submission", 2)


@pytest.mark.parametrize("raw", ["Live", "Over"])
def test_final_gate_waits_for_ufc_coms_final(raw):
    (b,), *_ = sources.parse_ufc(feed(raw, True), gate="final")
    assert b.status == "in_progress" and b.outcome_a is None and b.method is None
    (b,), *_ = sources.parse_ufc(feed("Final", True), gate="final")
    assert b.status == "final"


def test_no_gate_shows_an_incomplete_result():
    for gate in ("result", "final"):
        (b,), *_ = sources.parse_ufc(feed("Final", False), gate=gate)
        assert b.status == "in_progress" and b.method is None


def test_the_gate_defaults_to_the_setting_and_rejects_unknown_values(monkeypatch):
    monkeypatch.setattr(settings, "live_reveal_gate", "final")
    (b,), *_ = sources.parse_ufc(feed("Live", True))
    assert b.status == "in_progress"
    with pytest.raises(ValueError):
        sources.parse_ufc(feed("Live", True), gate="whenever")


# --- corrections -------------------------------------------------------------

def shown_win_for_a():
    first = poll(ufc("final", ("Win", "Loss"), "KO/TKO", 1, "4:10"), [espn(True, False)], [], 0)
    assert first.states[0].shown
    return first.states


def test_a_changed_winner_is_updated_and_marked_corrected():
    before = shown_win_for_a()
    out = poll(ufc("final", ("Loss", "Win"), "Submission", 2, "1:02"), [espn(False, True)], before, 5)
    s = out.states[0]
    assert s.shown and (s.outcome, s.winner_side, s.method) == ("win", "b", "Submission")
    assert s.corrected_at == T0 + timedelta(minutes=5)
    assert s.previous_result == {"outcome": "win", "winner_side": "a", "method": "KO/TKO",
                                 "end_round": 1, "end_time": "4:10"}
    assert any("corrected" in w for w in out.warnings) and not out.errors


def test_a_changed_method_or_time_is_a_correction_too():
    before = shown_win_for_a()
    out = poll(ufc("final", ("Win", "Loss"), "KO/TKO", 1, "4:12"), [espn(True, False)], before, 2)
    assert out.states[0].corrected_at == T0 + timedelta(minutes=2)
    assert out.states[0].previous_result["end_time"] == "4:10"


def test_a_correction_stays_marked_on_later_polls():
    before = shown_win_for_a()
    corrected = poll(ufc("final", ("Loss", "Win"), "Submission", 2, "1:02"), [espn(False, True)], before, 5).states
    later = poll(ufc("final", ("Loss", "Win"), "Submission", 2, "1:02"), [espn(False, True)], corrected, 6).states
    assert later[0].corrected_at == T0 + timedelta(minutes=5)


def test_a_change_before_the_result_was_shown_is_not_a_correction():
    # Still waiting for ESPN when UFC.com changes it: nobody saw the first version.
    first = poll(ufc("final", ("Win", "Loss"), "KO/TKO", 1, "4:10"), [espn(False, False, posted=False)], [], 0)
    assert first.states[0].hold_reason == "awaiting_espn"
    out = poll(ufc("final", ("Win", "Loss"), "KO/TKO", 1, "4:11"), [espn(False, False, posted=False)],
               first.states, 1)
    assert out.states[0].corrected_at is None


def test_a_result_that_drops_out_of_the_feed_is_kept():
    before = shown_win_for_a()
    out = poll(ufc("in_progress", raw="Live"), [espn(True, False)], before, 3)
    s = out.states[0]
    assert s.shown and (s.winner_side, s.method) == ("a", "KO/TKO") and s.corrected_at is None
    assert any("missing from UFC.com" in w for w in out.warnings)


def test_espns_own_verdict_is_recorded_even_when_it_disagrees():
    out = poll(ufc("final", ("Win", "Loss"), "KO/TKO", 1, "4:10"), [espn(False, True)], [], 0)
    s = out.states[0]
    assert (s.espn_status, s.espn_winner_side, s.espn_agrees) == ("STATUS_FINAL", "b", False)
    assert s.hold_reason == "sources_disagree" and not s.shown


def test_diff_lists_only_changed_fields():
    before = shown_win_for_a()
    same = poll(ufc("final", ("Win", "Loss"), "KO/TKO", 1, "4:10"), [espn(True, False)], before, 1).states
    assert diff(before[0], same[0]) == {}
    new = diff(None, before[0])
    assert new["status"] == [None, "final"] and new["winner_side"] == [None, "a"]


# --- names -------------------------------------------------------------------

def test_a_family_name_match_pairs_a_bout_when_the_other_fighter_matches():
    # ESPN's spelling on Dec 5 2026
    assert sources.orientation("Pavel Andrusca", "Mahammadali Osmanli",
                               "Mehemmedeli Osmanli", "Pavel Andrusca") == "swapped"
    # both fighters loose: no match
    assert sources.orientation("Pavel Andrusca", "Mahammadali Osmanli", "Petr Andrusca", "Mehemmedeli Osmanli") is None
    # a single name never matches on family name alone
    assert sources.orientation("Pavel Andrusca", "Osmanli", "Pavel Andrusca", "Mehemmedeli Osmanli") == "same"
    assert sources.orientation("Jean Silva", "Diego Lopes", "Bruno Silva", "Diego Lopes") == "same"


def test_two_bouts_fitting_the_loose_rule_pair_nothing():
    ours = [OurBout("F1", "Jean Silva", "Diego Lopes")]
    a = ufc("final", ("Win", "Loss"), "KO/TKO", 1, "1:00")
    b = UfcBout(**{**a.__dict__, "fight_id": 7002, "name_a": "Bruno Silva"})
    out = reconcile(ours, [replace_names(a, "Bruno Silva"), b], None, [], T0, espn_wait=WAIT)
    assert any("matches 2 UFC.com bouts" in w for w in out.warnings)


def replace_names(b: UfcBout, name_a: str) -> UfcBout:
    return UfcBout(**{**b.__dict__, "name_a": name_a})


# --- the polling window ------------------------------------------------------

def test_window_opens_15_minutes_before_the_first_section_for_12_hours():
    opens, closes = poller.window_for(date(2026, 12, 12), datetime(2026, 12, 12, 21, 0, tzinfo=timezone.utc))
    assert opens == datetime(2026, 12, 12, 20, 45, tzinfo=timezone.utc)
    assert closes - opens == timedelta(hours=12)


def test_without_section_times_the_window_covers_the_whole_event_date():
    opens, closes = poller.window_for(date(2026, 12, 12), None)
    assert opens == datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
    assert closes == datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
    # UFC 335's real times, and an early card abroad, both fall inside it
    for t in (datetime(2026, 12, 12, 21, 0, tzinfo=timezone.utc), datetime(2026, 12, 13, 5, 0, tzinfo=timezone.utc),
              datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc)):
        assert opens <= t < closes


def test_an_idle_poll_writes_nothing(monkeypatch):
    calls = []

    class Conn:
        def execute(self, *args, **kwargs):
            calls.append(args)

    class Engine:
        def connect(self):
            from contextlib import nullcontext
            return nullcontext(Conn())

        def begin(self):
            raise AssertionError("an idle poll opened a write transaction")

    monkeypatch.setattr(poller, "engine", Engine())
    monkeypatch.setattr(poller, "active_events", lambda conn, now: [])
    assert poller.poll_once(T0)["events"] == []
    assert calls == []


# --- shadow mode -------------------------------------------------------------

def test_the_live_route_answers_404_while_live_results_are_not_public(monkeypatch):
    from api.v1.endpoints import live

    monkeypatch.setattr(settings, "live_public", False)
    monkeypatch.setattr(live, "build", lambda *a, **k: pytest.fail("built a response in shadow mode"))
    with pytest.raises(HTTPException) as e:
        live.live_event("PV7G94", db=None)
    assert e.value.status_code == 404


def test_live_results_are_off_by_default():
    from core.config import Settings
    fresh = Settings(_env_file=None)
    assert fresh.live_public is False and fresh.live_reveal_gate == "result"


# --- the deployed end-to-end test's pieces -----------------------------------

def test_the_poller_refuses_public_or_odd_schema_names():
    from live.db import schema_engine
    for bad in ("public", "Live_E2E", "x; drop table y", ""):
        with pytest.raises(ValueError):
            schema_engine(bad)


def test_recorded_replay_serves_each_minute_as_recorded():
    from live.replay.recording import load
    from live.replay.server import RawBody, RecordedFeeds
    rec = load("dec05")
    feeds = RecordedFeeds(rec)
    assert feeds.serve("ufc", rec.ufc[0].at - timedelta(minutes=1))[0] == 503
    failed = next(r for r in rec.ufc if r.http_status == 502)
    assert feeds.serve("ufc", failed.at)[0] == 502
    status, body = feeds.serve("ufc", failed.at + timedelta(minutes=1, seconds=30))
    assert status == 200 and isinstance(body, RawBody)
    assert "LiveEventDetail" in json.loads(body)


def test_a_replay_clock_with_a_wall_start_resumes_after_a_restart():
    from live.replay.server import ReplayClock
    start, end = datetime(2026, 12, 5, 14, 30, tzinfo=timezone.utc), datetime(2026, 12, 5, 22, 44, tzinfo=timezone.utc)
    began = datetime.now(timezone.utc) - timedelta(minutes=10)
    clock = ReplayClock(start, end, 82.33, wall_start=began)   # about 6x
    assert abs((clock.now() - start).total_seconds() / 60 - 60) < 1


def test_a_corrected_result_carries_what_it_said_before():
    from api.v1.endpoints import live

    fights = [{"id": "F1", "fighter_a_name": "Abdul Hussein", "fighter_b_name": "Hecher Sosa", "position": 0,
               "section_start_at": T0, "has_prediction": True},
              {"id": "F2", "fighter_a_name": "Uran Satybaldiev", "fighter_b_name": "Ivan Gnizditskiy", "position": 1,
               "section_start_at": T0, "has_prediction": True}]

    def bout(fid, corrected, previous):
        return {"upcoming_fight_id": fid, "ufc_fight_id": 1, "segment": "Main", "segment_start_at": T0,
                "status": "final", "live_round": None, "hold_reason": None, "winner_side": "a", "outcome": "win",
                "method": "Decision - Unanimous", "end_round": 3, "end_time": "5:00", "espn_agrees": True,
                "corrected_at": corrected, "previous_result": previous, "bout_order": 1}

    rows = [bout("F1", T0 + timedelta(minutes=8),
                 {"outcome": "win", "winner_side": "b", "method": "Decision - Split", "end_round": 3, "end_time": "5:00"}),
            bout("F2", None, None)]
    event = {"status": "live", "last_ufc_ok_at": T0, "last_polled_at": T0}

    class Result:
        def __init__(self, data): self.data = data
        def mappings(self): return self
        def first(self): return self.data[0] if self.data else None
        def all(self): return self.data
        def __iter__(self): return iter(self.data)

    class Db:
        def execute(self, sql, params):
            q = sql.text
            if "FROM upcoming_events" in q: return Result([{"id": "E1", "event_name": "Test card"}])
            if "FROM upcoming_fights" in q: return Result(fights)
            if "FROM live_bouts" in q: return Result(rows)
            if "FROM live_events" in q: return Result([event])
            raise AssertionError(q)

    resp = live.build(Db(), "E1", T0 + timedelta(minutes=9))
    corrected, plain = (b.result for b in resp.bouts)
    assert corrected.previous.winner_name == "Hecher Sosa"
    assert (corrected.previous.method, corrected.previous.end_round) == ("Decision - Split", 3)
    assert plain.previous is None and plain.corrected_at is None
