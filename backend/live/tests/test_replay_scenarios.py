"""Every replay scenario, minute by minute, through the real parsers and reconcile rules.

No database and no network: the rebuilt feeds go straight into
sources.parse_ufc / parse_espn and reconcile(), exactly as the poller passes
them, and each minute's states are kept. The checks are about what a viewer
could have seen at any minute, not only how the night ended.
"""

import json
from dataclasses import replace

import pytest

from live import sources
from live.reconcile import OurBout, card_done, reconcile
from live.replay.rebuild import FIXTURES, load_nov21
from live.replay.scenarios import Scenario, ScenarioFeeds, available

CARD = json.loads((FIXTURES / "nov21_card.json").read_text(encoding="utf-8"))
OURS = [OurBout(f"F{i:02d}", f["fighter_a_name"], f["fighter_b_name"]) for i, f in enumerate(CARD["fights"])]
OURS.append(OurBout("F99", "Shoaib Yousaf", "John Mitchell"))   # on the card, no prediction (as seeded)


def run(scenario: str):
    """Replay a scenario; returns [(time, states, errors)] for every minute."""
    r = load_nov21()
    feeds = ScenarioFeeds(r, Scenario.load(scenario))
    states, history = [], []
    for t in r.minutes():
        if feeds.outage("ufc", t):
            history.append((t, [replace(s) for s in states], ["UFC.com feed unavailable"]))
            continue
        bouts, live_fight, live_round, _ = sources.parse_ufc(feeds.ufc(t))
        espn = None if feeds.outage("espn", t) else sources.parse_espn(feeds.espn(t))
        out = reconcile(OURS, bouts, espn, states, t, live_fight, live_round)
        states = out.states
        history.append((t, [replace(s) for s in states], out.errors))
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


@pytest.mark.parametrize("scenario", available())
def test_every_scenario_settles(scenario):
    _, history = run(scenario)
    assert card_done(history[-1][1])
