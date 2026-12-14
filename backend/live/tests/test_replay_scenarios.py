"""Every replay scenario, minute by minute, through the real parsers and reconcile rules.

No database and no network: what the replay server would send goes straight
into sources.parse_ufc / read_espn, espn_health and reconcile(), exactly as
the poller passes them, and each minute's states are kept. The checks are about what a viewer
could have seen at any minute, not only how the night ended.
"""

import json
from dataclasses import replace
from datetime import timedelta

import pytest

from core.config import settings
from live import sources
from live.reconcile import OurBout, card_done, espn_health, reconcile
from live.replay.rebuild import FIXTURES, load_nov21
from live.replay.scenarios import Scenario, ScenarioFeeds, available

ESPN_WAIT = timedelta(seconds=settings.live_espn_wait_seconds)

CARD = json.loads((FIXTURES / "nov21_card.json").read_text(encoding="utf-8"))
OURS = [OurBout(f"F{i:02d}", f["fighter_a_name"], f["fighter_b_name"]) for i, f in enumerate(CARD["fights"])]
OURS.append(OurBout("F99", "Shoaib Yousaf", "John Mitchell"))   # on the card, no prediction (as seeded)


def fetched(status: int, body) -> sources.Fetched:
    """What sources._get makes of a reply."""
    return sources.Fetched(True, 200, doc=body) if status == 200 else         sources.Fetched(False, status, error=f"HTTP {status}")


def run(scenario: str | Scenario):
    """Replay a scenario; returns [(time, states, errors)] for every minute."""
    r = load_nov21()
    feeds = ScenarioFeeds(r, scenario if isinstance(scenario, Scenario) else Scenario.load(scenario))
    states, history, espn_ok_at = [], [], r.minutes()[0]
    for t in r.minutes():
        ufc = fetched(*feeds.serve("ufc", t))
        if not ufc.ok:
            history.append((t, [replace(s) for s in states], ["UFC.com feed unavailable"]))
            continue
        bouts, live_fight, live_round, _ = sources.parse_ufc(ufc.doc)
        espn_reply = fetched(*feeds.serve("espn", t))
        espn, problem = sources.read_espn(espn_reply)
        espn_errors, _ = espn_health(espn_reply.ok, problem, espn_ok_at, t)
        espn_ok_at = t if espn is not None else espn_ok_at
        out = reconcile(OURS, bouts, espn, states, t, live_fight, live_round, espn_wait=ESPN_WAIT)
        states = out.states
        history.append((t, [replace(s) for s in states], espn_errors + out.errors))
    return r, history


def bout(states, name):
    hits = [s for s in states if name in s.label]
    assert len(hits) == 1, (name, [s.label for s in hits])
    return hits[0]


def shown(s):
    """What the card would show as a result: only a final, unheld one."""
    return (s.outcome, s.winner_side) if s.status == "final" and not s.hold_reason else None


def test_base_replay_ends_with_every_real_result_and_no_errors():
    r, history = run("base")
    final = history[-1][1]
    assert all(not errors for _, _, errors in history)
    assert card_done(final)
    real = {f["FightId"]: f for f in r.ufc_final["LiveEventDetail"]["FightCard"]}
    for s in final:
        f = real[s.ufc_fight_id]
        winner = [x["Name"]["LastName"] for x in f["Fighters"] if x["Outcome"]["Outcome"] == "Win"][0]
        assert s.outcome == "win" and s.method == f["Result"]["Method"]
        assert sources.tokens(winner) <= sources.tokens(s.fighter_a_name if s.winner_side == "a" else s.fighter_b_name)


def test_base_replay_shows_every_result_cross_checked():
    _, history = run("base")
    assert all(s.espn_agrees is True for s in history[-1][1])


def test_no_result_shows_before_ufc_com_posts_it():
    r, history = run("base")
    for t, states, _ in history:
        for s in states:
            if shown(s):
                assert r.original(t) >= r.clocks[s.ufc_fight_id].result_at, (s.label, t)


def test_in_progress_and_round_follow_the_tracking_timestamps():
    r, history = run("base")
    main = r.clocks[13197]
    seen_rounds = {s.live_round for t, states, _ in history for s in states
                   if s.ufc_fight_id == 13197 and s.status == "in_progress"}
    assert seen_rounds >= {1, 2}
    for t, states, _ in history:
        s = bout(states, "Prochazka")
        if r.original(t) < main.opened:
            assert s.status == "scheduled"


def test_draw_never_shows_a_winner():
    _, history = run("draw")
    for _, states, errors in history:
        assert shown(bout(states, "Hooker")) in (None, ("draw", None))
        assert not errors
    assert shown(bout(history[-1][1], "Hooker")) == ("draw", None)


def test_no_contest_never_shows_a_winner():
    _, history = run("no_contest")
    for _, states, errors in history:
        assert shown(bout(states, "Albazi")) in (None, ("no_contest", None))
        assert not errors
    end = bout(history[-1][1], "Albazi")
    assert shown(end) == ("no_contest", None) and end.method == "Could Not Continue"


def test_cancelled_bout_is_cancelled_and_never_has_a_result():
    _, history = run("cancelled")
    assert all(shown(bout(states, "Gaziev")) is None for _, states, _ in history)
    assert bout(history[-1][1], "Gaziev").status == "cancelled"
    assert card_done(history[-1][1])


def test_late_replacement_takes_the_place_of_our_bout_with_no_prediction():
    _, history = run("late_replacement")
    final = history[-1][1]
    ours = bout(final, "Abdullayev")
    assert ours.status == "off_card" and ours.ufc_fight_id is None
    new = bout(final, "Fakhretdinov")
    assert new.upcoming_fight_id is None and new.status == "final"
    assert all(shown(bout(states, "Abdullayev")) is None for _, states, _ in history)


def test_outage_reports_every_missed_poll_and_catches_up_after():
    r, history = run("feed_outage")
    down = [t for t, _, errors in history if "UFC.com feed unavailable" in errors]
    assert len(down) == 12
    before = bout(next(states for t, states, _ in history if t == down[0]), "Horiguchi")
    during = [bout(states, "Horiguchi") for t, states, _ in history if t in down]
    assert all(s.status == before.status for s in during)   # nothing invented while blind
    after = next(states for t, states, _ in history if t > down[-1])
    assert shown(bout(after, "Horiguchi")) == ("win", "a")


def test_disagreement_holds_the_result_and_errors_after_five_minutes():
    _, history = run("sources_disagree")
    held = [(t, errors) for t, states, errors in history if bout(states, "Aliskerov").hold_reason == "sources_disagree"]
    assert 7 <= len(held) <= 9
    erroring = [t for t, errors in held if any("disagreed" in e for e in errors)]
    assert erroring and (erroring[0] - held[0][0]).total_seconds() > 5 * 60
    # Never shown as anyone's win while they disagree; Aliskerov's win shows after.
    for _, states, _ in history:
        assert shown(bout(states, "Aliskerov")) in (None, ("win", "b"))
    assert shown(bout(history[-1][1], "Aliskerov")) == ("win", "b")


def test_unreadable_espn_is_an_error_each_poll_and_never_stops_ufc_com():
    r, history = run("espn_malformed")
    bad = [t for t, _, errors in history if any("ESPN reply unreadable" in e for e in errors)]
    assert len(bad) == 12
    # UFC.com kept being read: Topuria vs. Luna went final during the bad replies.
    during = [bout(states, "Topuria") for t, states, _ in history if t in bad]
    assert during[0].status == "in_progress" and during[-1].status == "final"
    assert not any(errors for t, _, errors in history if t not in bad)


def test_result_waits_for_espn_then_shows_unchecked_then_cross_checked():
    _, history = run("espn_malformed")
    topuria = [(t, bout(states, "Topuria")) for t, states, _ in history]
    first_final = next(t for t, s in topuria if s.status == "final")
    waiting = [t for t, s in topuria if s.hold_reason == "awaiting_espn"]
    unchecked = [t for t, s in topuria if shown(s) and s.espn_agrees is None]
    checked = [t for t, s in topuria if shown(s) and s.espn_agrees is True]
    assert waiting[0] == first_final and waiting[-1] < first_final + ESPN_WAIT
    assert unchecked and unchecked[0] == first_final + ESPN_WAIT     # shown the poll the wait ends
    assert checked and checked[0] > unchecked[-1]                     # and cross-checked once ESPN reads again
    assert {shown(s) for _, s in topuria} == {None, shown(topuria[-1][1])}   # one result, never another


def test_disagreement_stays_held_while_espn_is_down():
    disagree = Scenario.load("sources_disagree")
    # ESPN goes down 3 minutes into the disagreement, until after it would have corrected.
    disagree.outages = [{"source": "espn", "fight_id": 13192, "from": "unofficial_winner",
                         "offset_minutes": 3, "minutes": 10, "http_status": 503}]
    _, history = run(disagree)
    states = [(t, bout(s, "Aliskerov")) for t, s, _ in history]
    first_held = next(t for t, s in states if s.hold_reason == "sources_disagree")
    down = [s for t, s in states if first_held + timedelta(minutes=3) <= t < first_held + timedelta(minutes=13)]
    assert down and all(s.hold_reason == "sources_disagree" for s in down)
    assert shown(states[-1][1]) == ("win", "b") and states[-1][1].espn_agrees is True


@pytest.mark.parametrize("scenario", available())
def test_every_scenario_settles(scenario):
    _, history = run(scenario)
    assert card_done(history[-1][1])


def test_fast_polling_runs_from_the_first_bout_until_the_card_settles():
    """On the recorded Nov 21 card, polling speeds up only between the first bout and the last result."""
    from live.poller import under_way
    _, history = run("base")
    flags = [under_way(states) for _, states, _ in history]
    first, last = flags.index(True), len(flags) - 1 - flags[::-1].index(True)
    assert not any(flags[:first])                           # pre-card: once a minute
    assert all(flags[first:last + 1])                       # no slow gap mid-card
    assert not any(flags[last + 1:]) and card_done(history[-1][1])
    assert any(s.status == "in_progress" for s in history[first][1])
    print(f"fast for {last - first + 1} of {len(flags)} recorded minutes")
