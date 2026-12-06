"""The real Dec 5 2026 card, minute by minute, through the parsers and reconcile rules.

The fixture is what record_live_feeds.py stored that night (recording ufc-1352,
live/replay/recording.py), including UFC.com's three HTTP 502s, so nothing in
these tests is inferred. They pin down what the Phase 1 rules do with a real
night: when each result shows, under each reveal gate, and that nothing was
corrected or held.
"""

import json
import statistics
from dataclasses import replace
from datetime import timedelta

import pytest

from core.config import settings
from live import sources
from live.reconcile import OurBout, card_done, espn_health, reconcile
from live.replay.recording import load

ESPN_WAIT = timedelta(seconds=settings.live_espn_wait_seconds)
REC = load("dec05")
OURS = [OurBout(f["id"], f["fighter_a_name"], f["fighter_b_name"], f["position"]) for f in REC.card["fights"]]


def fetched(reply) -> sources.Fetched:
    if reply is None:
        return sources.Fetched(False, None, error="no reply recorded")
    if reply.http_status != 200:
        return sources.Fetched(False, reply.http_status, error=reply.error or f"HTTP {reply.http_status}")
    return sources.Fetched(True, 200, doc=json.loads(reply.body))


def run(gate: str):
    """[(time, states, errors, warnings)] for every recorded poll, as the poller would see them."""
    states, history, espn_ok_at = [], [], REC.polls()[0][0]
    for t, ufc_reply, espn_reply in REC.polls():
        ufc = fetched(ufc_reply)
        if not ufc.ok:
            history.append((t, [replace(s) for s in states], [f"UFC.com {ufc.error}"], []))
            continue
        bouts, live_fight, live_round, _ = sources.parse_ufc(ufc.doc, gate=gate)
        espn = fetched(espn_reply)
        espn_bouts, problem = sources.read_espn(espn)
        espn_errors, _ = espn_health(espn.ok, problem, espn_ok_at, t)
        espn_ok_at = t if espn_bouts is not None else espn_ok_at
        out = reconcile(OURS, bouts, espn_bouts, states, t, live_fight, live_round, espn_wait=ESPN_WAIT)
        states = out.states
        history.append((t, [replace(s) for s in states], espn_errors + out.errors, out.warnings))
    return history


@pytest.fixture(scope="module")
def by_result():
    return run("result")


@pytest.fixture(scope="module")
def by_final():
    return run("final")


def first_shown(history) -> dict:
    """{our fight id: (time first shown, UFC.com's raw status then)}."""
    out = {}
    for t, states, _, _ in history:
        for s in states:
            if s.shown and s.upcoming_fight_id not in out:
                out[s.upcoming_fight_id] = (t, s.raw_status)
    return out


def last_ufc_doc() -> dict:
    return json.loads(next(r.body for r in reversed(REC.ufc) if r.http_status == 200))


def test_the_only_errors_are_ufc_coms_three_502s(by_result):
    errors = [(t.strftime("%H:%M"), e) for t, _, errs, _ in by_result for e in errs]
    assert errors == [("16:39", "UFC.com HTTP 502"), ("16:48", "UFC.com HTTP 502"), ("18:00", "UFC.com HTTP 502")]


def test_every_bout_ends_with_ufc_coms_final_result_cross_checked(by_result):
    final = by_result[-1][1]
    assert card_done(final)
    assert len(final) == len(OURS) == 14
    real = {}
    for f in last_ufc_doc()["LiveEventDetail"]["FightCard"]:
        names = [f"{x['Name']['FirstName']} {x['Name']['LastName']}".strip() for x in f["Fighters"]]
        winner = next((n for n, x in zip(names, f["Fighters"]) if x["Outcome"]["Outcome"] == "Win"), None)
        real[f["FightId"]] = (winner, f["Result"]["Method"], f["Result"]["EndingRound"])
    for s in final:
        winner_name = s.fighter_a_name if s.winner_side == "a" else s.fighter_b_name
        expected_winner, method, rnd = real[s.ufc_fight_id]
        assert sources.tokens(winner_name) & sources.tokens(expected_winner), s.label
        assert (s.method, s.end_round) == (method, rnd), s.label
        assert s.espn_agrees is True and s.espn_winner_side == s.winner_side, s.label


def test_nothing_was_corrected_and_no_shown_result_was_hidden_again(by_result):
    for _, states, _, warnings in by_result:
        assert not any("corrected" in w for w in warnings)
    assert not any(s.corrected_at for s in by_result[-1][1])
    seen = set()
    for _, states, _, _ in by_result:
        for s in states:
            if s.shown:
                seen.add(s.upcoming_fight_id)
            else:
                assert s.upcoming_fight_id not in seen, s.label


def test_espn_final_before_its_winner_flag_held_one_bout_for_one_poll(by_result):
    # 17:17Z: ESPN read STATUS_FINAL for Rebecki vs Brener a minute before it
    # flagged the winner, so for that poll it looked like no winner. The result
    # had not been shown yet, and showed cross-checked at 17:18.
    held = [(t.strftime("%H:%M"), s.label) for t, states, _, _ in by_result
            for s in states if s.hold_reason == "sources_disagree"]
    assert held == [("17:17", "Mateusz Rebecki vs Elves Brener")]


def test_result_gate_shows_results_before_ufc_coms_final(by_result, by_final):
    early, late = first_shown(by_result), first_shown(by_final)
    assert set(early) == set(late) == {o.fight_id for o in OURS}
    assert all(raw == "Final" for _, raw in late.values())
    shown_before_final = [k for k, (_, raw) in early.items() if raw in ("Live", "Over")]
    assert len(shown_before_final) == 13
    gains = [(late[k][0] - early[k][0]).total_seconds() / 60 for k in early]
    assert min(gains) >= 0
    assert 8 <= statistics.median(gains) <= 9
    assert max(gains) == pytest.approx(23, abs=0.1)


def test_a_result_never_shows_without_a_method_and_both_outcomes(by_result):
    for _, states, _, _ in by_result:
        for s in states:
            if s.shown:
                assert s.outcome in ("win", "draw", "no_contest") and s.method


def test_espn_status_and_winner_are_recorded_for_every_bout(by_result):
    final = by_result[-1][1]
    assert {s.espn_status for s in final} == {"STATUS_FINAL"}
    assert all(s.espn_posted_at is not None for s in final)


def test_a_502_keeps_the_last_good_state(by_result):
    for i, (t, states, errors, _) in enumerate(by_result):
        if errors and errors[0].startswith("UFC.com"):
            assert [s.result() for s in states] == [s.result() for s in by_result[i - 1][1]]


def test_the_comparison_reads_the_same_facts_from_the_recording():
    from live.replay.compare import truth_from
    truth = truth_from(REC)
    assert len(truth) == 14
    assert all(t.result and len(t.results_seen) == 1 for t in truth.values())   # never changed once shown
    assert all(t.first_complete_at <= t.first_final_at for t in truth.values())
    assert all(t.espn_winner and sources.tokens(t.espn_winner) & sources.tokens(t.result[0]) for t in truth.values())


def test_the_hold_report_rebuilds_each_bouts_hold_from_its_change_history(by_result):
    from live.reconcile import diff
    from live.replay.compare import holds_from
    rows, prev = [], {}
    for t, states, _, _ in by_result:
        for s in states:
            changed = diff(prev.get(s.ufc_fight_id), s)
            if changed:
                rows.append({"changed_at": t, "ufc_fight_id": s.ufc_fight_id, "changes": changed})
            prev[s.ufc_fight_id] = s
    holds = holds_from(rows)
    assert len(holds) == 14 and all(h.had_at and h.shown_at for h in holds.values())
    rebecki = next(h for fid, h in holds.items() if "Rebecki" in prev[fid].label)
    assert (rebecki.held_at.strftime("%H:%M"), rebecki.shown_at.strftime("%H:%M")) == ("17:17", "17:18")
    # ESPN read Final before it flagged a winner: no winner, never the other one.
    assert rebecki.reasons == ["sources_disagree"] and rebecki.espn_no_winner and not rebecki.espn_other_winner
    others = [h for fid, h in holds.items() if "Rebecki" not in prev[fid].label]
    assert not any(h.espn_disagreed for h in others)
    # A held bout shows later than it would have without the hold; an unheld one at once.
    assert all((h.shown_at > h.had_at) == bool(h.held_at) for h in holds.values())
