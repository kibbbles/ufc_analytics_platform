"""
Tests for round_renumbering.plan_renumbering: fight_stats ROUND labels become
1..N per fight and fighter, in their order, and nothing else changes.

Run from backend/:
    pytest scraper/tests/test_round_renumbering.py -v
"""

from scraper.round_renumbering import plan_renumbering
from scraper.validate_etl import round_label_mismatches

A, B = "Allen Frye Jr.", "Guilherme Pat"


def _rows(fight_id, labels_by_fighter):
    out = []
    for fighter, labels in labels_by_fighter.items():
        for i, label in enumerate(labels):
            out.append((f"{fight_id}-{fighter}-{i}", fight_id, fighter, label))
    return out


def _apply(rows, plan):
    new = {c.row_id: c.new for c in plan.changes}
    return [(rid, fid, f, new.get(rid, lbl)) for rid, fid, f, lbl in rows]


def _labels(rows, fighter):
    return sorted((lbl for _, _, f, lbl in rows if f == fighter), key=lambda s: int(s.split()[-1]))


def test_gapped_labels_become_one_to_n_in_order():
    rows = _rows("f1", {A: ["Round 2", "Round 4", "Round 6"], B: ["Round 6", "Round 2", "Round 4"]})
    plan = plan_renumbering(rows)
    after = _apply(rows, plan)
    assert _labels(after, A) == ["Round 1", "Round 2", "Round 3"]
    assert _labels(after, B) == ["Round 1", "Round 2", "Round 3"]
    # order kept: the row that was round 6 is now round 3
    assert {c.old: c.new for c in plan.changes if c.fighter == A} == {
        "Round 2": "Round 1", "Round 4": "Round 2", "Round 6": "Round 3"}
    assert plan.groups_changed == 2 and plan.fights_changed == 1
    # the round-label check then passes for a 3-round fight
    assert round_label_mismatches([(f, n, r) for _, f, n, r in after], {"f1": "3"}) == []


def test_bare_labels_keep_their_form():
    rows = _rows("f1", {A: ["2", "4"], B: ["2", "4"]})
    assert {c.new for c in plan_renumbering(rows).changes} == {"1", "2"}


def test_already_correct_labels_are_unchanged():
    rows = (_rows("f1", {A: ["Round 1", "Round 2", "Round 3"], B: ["Round 3", "Round 1", "Round 2"]})
            + _rows("f2", {A: ["1"], B: ["1"]}))
    plan = plan_renumbering(rows)
    assert plan.changes == [] and plan.groups_changed == 0


def test_renumbering_twice_changes_nothing_the_second_time():
    rows = _rows("f1", {A: ["Round 2", "Round 4", "Round 6"], B: ["Round 2", "Round 4", "Round 6"]})
    once = _apply(rows, plan_renumbering(rows))
    assert plan_renumbering(once).changes == []


def test_short_fight_is_unchanged_and_still_reported():
    # The 219 short fights lost a round: a 3-round fight stored as rounds 1 and 2.
    # Their labels are already 1..N, so nothing moves, and the count check still fires.
    rows = _rows("short", {A: ["Round 1", "Round 2"], B: ["Round 1", "Round 2"]})
    assert plan_renumbering(rows).changes == []
    mism = round_label_mismatches([(f, n, r) for _, f, n, r in rows], {"short": "3"})
    assert [m.fight_id for m in mism] == ["short"]


def test_gapped_fight_missing_a_round_is_renumbered_and_still_reported():
    # 2, 4 for a 3-round fight: renumbered to 1, 2, and the missing round is still caught.
    rows = _rows("f1", {A: ["Round 2", "Round 4"], B: ["Round 2", "Round 4"]})
    after = _apply(rows, plan_renumbering(rows))
    assert _labels(after, A) == ["Round 1", "Round 2"]
    assert [m.fight_id for m in round_label_mismatches([(f, n, r) for _, f, n, r in after], {"f1": "3"})] == ["f1"]


def test_null_rounds_on_placeholder_rows_are_skipped():
    # Early cards have placeholder rows with no fighter and no round.
    rows = [("p1", "old", None, None), ("p2", "old", None, None)]
    plan = plan_renumbering(rows)
    assert plan.changes == [] and plan.groups_skipped == 1


def test_a_null_or_unreadable_label_leaves_that_fighter_alone():
    rows = (_rows("f1", {A: ["Round 2", None, "Round 6"]})
            + _rows("f2", {A: ["Round 2", "Totals"]}))
    plan = plan_renumbering(rows)
    assert plan.changes == [] and plan.groups_skipped == 2


def test_repeated_labels_leave_that_fighter_alone():
    rows = _rows("f1", {A: ["Round 2", "Round 2", "Round 4"], B: ["Round 2", "Round 4"]})
    plan = plan_renumbering(rows)
    assert {c.fighter for c in plan.changes} == {B}
    assert plan.groups_skipped == 1


def test_fighters_are_renumbered_independently():
    rows = _rows("f1", {A: ["Round 2", "Round 4"], B: ["Round 1", "Round 2"]})
    plan = plan_renumbering(rows)
    assert {c.fighter for c in plan.changes} == {A}
