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


# ---------------------------------------------------------------------------
# The three modes, against a connection that records what it is asked to do.
# ---------------------------------------------------------------------------

import logging  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import scraper.repair_short_rounds as repair_mod  # noqa: E402
from scraper.repair_short_rounds import Repair  # noqa: E402


class _Result:
    def __init__(self, rows=(), one=None, scalar=None, rowcount=0):
        self._rows, self._one, self._scalar, self.rowcount = list(rows), one, scalar, rowcount

    def __iter__(self):
        return iter(self._rows)

    def one(self):
        return self._one

    def scalar(self):
        return self._scalar

    def scalars(self):
        return SimpleNamespace(all=lambda: list(self._rows))


class _Conn:
    """Holds 2CR5W0's 4 stored rows; records statements, commits and rollbacks."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.pending = list(self.db.rows)
        return self

    def __exit__(self, *exc):
        return False   # leaving without commit discards self.pending, as SQLAlchemy does

    def execute(self, sql, params=None):
        s = sql.text
        self.db.log.append(s.split()[0].upper())
        if s.startswith('SELECT id FROM'):
            return _Result()
        if 'FROM fight_details' in s:
            return _Result(one=SimpleNamespace(event_id='EV', EVENT='UFC', BOUT=BOUT, ROUND='3'))
        if s.startswith('SELECT "FIGHTER"'):
            return _Result(rows=[r['fighter'] for r in self.pending])
        if s.startswith('DELETE'):
            n, self.pending = len(self.pending), []
            return _Result(rowcount=n)
        if s.startswith('INSERT'):
            self.pending.append({'fighter': params['fighter'], 'round': params['round']})
            return _Result()
        if s.startswith('SELECT count(*)'):
            return _Result(scalar=len(self.pending))
        raise AssertionError(f'unexpected SQL: {s[:60]}')

    def commit(self):
        self.db.log.append('COMMIT')
        self.db.rows = list(self.pending)

    def rollback(self):
        self.db.log.append('ROLLBACK')
        self.pending = list(self.db.rows)


@pytest.fixture()
def db(monkeypatch):
    state = SimpleNamespace(log=[], rows=[{'fighter': f, 'round': r} for r in ('1', '2') for f in (FRYE, PAT)])
    monkeypatch.setattr(repair_mod, 'engine', SimpleNamespace(connect=lambda: _Conn(state)))
    return state


def _run(**mode):
    r = Repair(**mode)
    ok = r.fight('2CR5W0', _rows(3))
    return r, ok


def test_a_dry_run_only_reads(db):
    r, ok = _run(apply=False)
    assert ok and 'DELETE' not in db.log and 'INSERT' not in db.log and 'COMMIT' not in db.log
    assert len(db.rows) == 4


def test_a_rehearsal_runs_every_write_and_then_rolls_back(db, caplog):
    with caplog.at_level(logging.INFO, logger='repair_short_rounds'):
        r, ok = _run(apply=True, rehearse=True)
        code = r.summary()
    assert ok and code == 0
    assert db.log[-1] == 'ROLLBACK' and 'COMMIT' not in db.log
    assert db.log.count('DELETE') == 1 and db.log.count('INSERT') == 6
    assert len(db.rows) == 4          # still the 4 short rows
    assert 'rolled back' in caplog.text and 'REPAIRED' not in caplog.text
    assert 'post_scrape_clean' not in caplog.text


def test_a_real_run_commits(db, caplog):
    with caplog.at_level(logging.INFO, logger='repair_short_rounds'):
        r, ok = _run(apply=True)
        r.summary()
    assert ok and db.log[-1] == 'COMMIT' and 'ROLLBACK' not in db.log
    assert sorted((x['round'], x['fighter']) for x in db.rows) == sorted((str(n), f) for n in (1, 2, 3) for f in (FRYE, PAT))
    assert 'rolled back' not in caplog.text and 'post_scrape_clean' in caplog.text


def test_refused_rows_never_reach_a_delete(db):
    r = Repair(apply=True)
    assert not r.fight('2CR5W0', _rows(2))
    assert 'DELETE' not in db.log and len(db.rows) == 4 and r.summary() == 1


def test_rehearse_without_apply_is_an_error():
    with pytest.raises(ValueError):
        Repair(apply=False, rehearse=True)
