"""
Tests for the checks repair_short_rounds.py runs before replacing a fight's rows.

A wrong set of rows must be refused before anything is deleted. 2CR5W0 (Allen Frye
Jr. vs. Guilherme Pat, a 3-round decision) is the fight the bug was confirmed on.

Run from backend/:
    pytest scraper/tests/test_repair_short_rounds.py -v
"""

import pytest

from scraper.repair_short_rounds import COLUMNS, INSERT, RepairError, check

FRYE, PAT = 'Allen Frye Jr.', 'Guilherme Pat'
BOUT = f'{FRYE} vs. {PAT}'


def _rows(rounds=3, fighters=(FRYE, PAT)):
    return [{'round': str(r), 'fighter': f, 'sig_str': '1 of 2'} for r in range(1, rounds + 1) for f in fighters]


def test_three_full_rounds_for_both_fighters_pass():
    check('2CR5W0', _rows(3), 3, {FRYE, PAT}, BOUT)


def test_a_fight_with_no_stored_rows_is_checked_against_its_bout():
    check('X', _rows(1), 1, set(), BOUT)
    with pytest.raises(RepairError, match='BOUT'):
        check('X', _rows(1, (FRYE, 'Someone Else')), 1, set(), BOUT)


@pytest.mark.parametrize('rows, why', [
    # The bug itself: round 1 dropped, the rest relabelled.
    (_rows(2), 'rounds'),
    # The summary row kept as an extra round.
    (_rows(4), 'rounds'),
    # A round twice for one fighter.
    (_rows(3) + [{'round': '3', 'fighter': FRYE}], 'rounds'),
    # Round labels that are not 1..n.
    ([{**r, 'round': str(int(r['round']) + 1)} for r in _rows(3)], 'rounds'),
    ([], 'no rows'),
    (_rows(3, (FRYE,)), '1 fighters'),
    (_rows(3) + [{'round': '1', 'fighter': ''}], 'no fighter name'),
])
def test_rows_that_do_not_fit_the_fight_are_refused(rows, why):
    with pytest.raises(RepairError, match=why):
        check('2CR5W0', rows, 3, {FRYE, PAT}, BOUT)


def test_other_fighters_than_the_stored_ones_are_refused():
    with pytest.raises(RepairError, match='stored'):
        check('2CR5W0', _rows(3, (FRYE, 'Guilherme Pat Jr.')), 3, {FRYE, PAT}, BOUT)


def test_a_key_the_table_has_no_column_for_is_refused():
    rows = _rows(3)
    rows[0]['sig_str_landed'] = '19'
    with pytest.raises(RepairError, match='unexpected keys'):
        check('2CR5W0', rows, 3, {FRYE, PAT}, BOUT)


def test_insert_writes_every_scraped_column():
    sql = INSERT.text
    for col in COLUMNS.values():
        assert f'"{col}"' in sql
    for key in COLUMNS:
        assert f':{key}' in sql
