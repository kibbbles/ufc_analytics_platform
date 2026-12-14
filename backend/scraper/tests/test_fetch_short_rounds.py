"""
Tests for the round relabeling fetch_short_rounds.py applies to parsed rows.

Run from backend/:
    pytest scraper/tests/test_fetch_short_rounds.py -v
"""

from scraper.fetch_short_rounds import relabel


def _rows(labels, fighters=('A', 'B')):
    return [{'round': str(r), 'fighter': f} for r in labels for f in fighters]


def _labels(rows, fighter='A'):
    return [r['round'] for r in rows if r['fighter'] == fighter]


def test_even_labels_become_one_to_n():
    rows = relabel(_rows([2, 4, 6]))
    assert _labels(rows, 'A') == _labels(rows, 'B') == ['1', '2', '3']


def test_a_one_round_fight_labelled_2_becomes_1():
    assert _labels(relabel(_rows([2]))) == ['1']


def test_correct_labels_are_left_alone_and_relabel_is_idempotent():
    rows = relabel(_rows([1, 2, 3]))
    assert _labels(rows) == ['1', '2', '3']
    assert _labels(relabel(rows)) == ['1', '2', '3']


def test_other_patterns_are_left_for_the_repair_check_to_reject():
    for labels in ([2, 4, 5], [2, 6], [4, 6], [1, 3]):
        assert _labels(relabel(_rows(labels))) == [str(x) for x in labels]


def test_each_fighter_is_judged_on_their_own_labels():
    rows = _rows([2, 4], ('A',)) + _rows([1, 3], ('B',))
    relabel(rows)
    assert _labels(rows, 'A') == ['1', '2']
    assert _labels(rows, 'B') == ['1', '3']
