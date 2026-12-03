"""
Tests for the round-label check in validate_etl.py.

Each fighter's ROUND labels must be exactly 1 to the recorded finish round, once
each. A mismatch is a WARN that pipeline-health turns into its own issue; it never
fails the ETL run, so it never stops feature engineering, retraining or deploys.

Run from backend/:
    pytest scraper/tests/test_round_labels.py -v
"""

from datetime import date
from types import SimpleNamespace

import pytest

import scraper.validate_etl as v
from scraper.validate_etl import (
    CheckResult, load_round_label_exceptions, round_label_mismatches, round_label_status,
)

A, B = 'Allen Frye Jr.', 'Guilherme Pat'


def _fight(fid, labels_a, labels_b=None, a=A, b=B):
    rows = [(fid, a, r) for r in labels_a]
    rows += [(fid, b, r) for r in (labels_a if labels_b is None else labels_b)]
    return rows


# ---------------------------------------------------------------------------
# round_label_mismatches
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('labels', [['1', '2', '3'], ['Round 1', 'Round 2', 'Round 3'], ['3', '1', '2']])
def test_rounds_one_to_finish_match(labels):
    assert round_label_mismatches(_fight('F', labels), {'F': '3'}) == []


@pytest.mark.parametrize('labels_a, labels_b, finish', [
    (['1', '2'], None, '3'),             # the short-rounds bug: round 1 dropped, rest relabelled
    (['2', '4', '6'], None, '3'),        # header bodies counted as rounds
    (['2'], None, '1'),                  # UFC 1 as first stored
    (['1', '2', '3'], ['1', '2'], '3'),  # one fighter short
    (['1', '1', '2'], None, '2'),        # a round twice
    (['1', '2', '3', '4'], None, '3'),   # a summary row kept as a round
    (['1', 'Totals'], None, '1'),        # a label that is not a round
])
def test_anything_else_is_a_mismatch(labels_a, labels_b, finish):
    [m] = round_label_mismatches(_fight('F', labels_a, labels_b), {'F': finish})
    assert m.fight_id == 'F'


def test_a_fight_with_one_fighter_is_a_mismatch():
    [m] = round_label_mismatches([('F', A, '1')], {'F': '1'})
    assert list(m.labels) == [A]


def test_rows_with_no_fighter_and_no_round_are_reported_not_an_error():
    # The 21 early fights (1994-1998): UFCStats has no round data, and each fight
    # holds two rows whose fighter and round are both NULL.
    rows = [('a1db4c91', None, None), ('a1db4c91', None, None)]
    [m] = round_label_mismatches(rows, {'a1db4c91': '1'})
    assert m.labels == {'(no fighter)': ['NULL', 'NULL']}
    assert 'finish round 1' in m.line() and '(no fighter): NULL, NULL' in m.line()


@pytest.mark.parametrize('finish', [None, '', 'N/A'])
def test_a_missing_or_unreadable_finish_round_is_a_mismatch(finish):
    [m] = round_label_mismatches(_fight('F', ['1']), {'F': finish})
    assert m.finish_round == finish


def test_rows_without_a_fight_id_are_ignored():
    assert round_label_mismatches([(None, A, '1')], {}) == []


def test_the_line_names_the_fight_its_labels_and_its_finish_round():
    [m] = round_label_mismatches(_fight('2CR5W0', ['1', '2']), {'2CR5W0': '3'})
    m.bout, m.event_date = f'{A} vs. {B}', date(2025, 12, 13)
    assert m.line() == (f'`2CR5W0` 2025-12-13 {A} vs. {B} - finish round 3; '
                        f'{A}: 1, 2; {B}: 1, 2')


# ---------------------------------------------------------------------------
# round_label_status: the shared check, against a fake connection
# ---------------------------------------------------------------------------

class _Conn:
    def __init__(self, stat_rows, finishes):
        self.stat_rows = stat_rows
        self.meta = [SimpleNamespace(fight_id=f, finish_round=r, bout='X vs. Y', date_proper=date(2026, 1, 1))
                     for f, r in finishes.items()]

    def execute(self, sql):
        rows = self.stat_rows if 'FROM fight_stats' in sql.text else self.meta
        return SimpleNamespace(fetchall=lambda: rows)


@pytest.fixture()
def exceptions(tmp_path):
    def write(text):
        p = tmp_path / 'exceptions.csv'
        p.write_text(text, encoding='utf-8')
        return str(p)
    return write


def test_the_exceptions_file_excuses_listed_fights_only(exceptions):
    conn = _Conn(_fight('SHORT', ['1', '2']) + _fight('NEW', ['2', '4']) + _fight('OK', ['1']),
                 {'SHORT': '3', 'NEW': '2', 'OK': '1'})
    unexpected, excused, now_matching, error = round_label_status(
        conn, exceptions('fight_id,reason,detail\nSHORT,short-rounds-repair,x\n'))
    assert [m.fight_id for m in unexpected] == ['NEW']
    assert [m.fight_id for m in excused] == ['SHORT']
    assert now_matching == [] and error is None


def test_the_early_null_rows_are_excused_without_error(exceptions):
    conn = _Conn([('a1db4c91', None, None), ('a1db4c91', None, None)], {'a1db4c91': '1'})
    unexpected, excused, now_matching, error = round_label_status(
        conn, exceptions('fight_id,reason,detail\na1db4c91,ufcstats-no-round-data,x\n'))
    assert unexpected == [] and [m.fight_id for m in excused] == ['a1db4c91'] and error is None


def test_a_repaired_exception_is_listed_for_removal(exceptions):
    conn = _Conn(_fight('FIXED', ['1', '2', '3']), {'FIXED': '3', 'NOSTATS': '1'})
    unexpected, excused, now_matching, error = round_label_status(
        conn, exceptions('fight_id,reason,detail\nFIXED,short-rounds-repair,x\nNOSTATS,short-rounds-repair,x\n'))
    assert now_matching == ['FIXED']          # an exception with no stats yet is not "now matching"
    assert unexpected == [] and excused == []


@pytest.mark.parametrize('text, why', [
    ('fight_id,reason\nF,\n', 'required'),
    ('fight_id,reason\nF,a\nF,b\n', 'twice'),
])
def test_a_broken_exceptions_file_excuses_nothing_and_says_why(exceptions, text, why):
    conn = _Conn(_fight('F', ['1', '2']), {'F': '3'})
    unexpected, excused, _, error = round_label_status(conn, exceptions(text))
    assert why in error and [m.fight_id for m in unexpected] == ['F'] and excused == []


def test_a_missing_exceptions_file_excuses_nothing(tmp_path):
    conn = _Conn(_fight('F', ['1', '2']), {'F': '3'})
    unexpected, _, _, error = round_label_status(conn, str(tmp_path / 'absent.csv'))
    assert error and len(unexpected) == 1


# ---------------------------------------------------------------------------
# Severity: a label problem warns, it never fails the run
# ---------------------------------------------------------------------------

def test_warn_max_count_warns_and_never_fails():
    assert CheckResult('x', 3, 0, 'warn_max_count').status == 'WARN'
    assert CheckResult('x', 0, 0, 'warn_max_count').status == 'PASS'


def test_label_warnings_leave_the_overall_result_passing(monkeypatch):
    for name in ('check_fk_completeness', 'check_quality_cleanup', 'check_derived_columns',
                 'check_type_parsing', 'check_row_counts', 'check_identity_integrity',
                 'check_stat_ingestion'):
        monkeypatch.setattr(v, name, lambda conn: [CheckResult('ok', 0, 0, 'max_count')])
    monkeypatch.setattr(v, 'check_round_labels', lambda conn: [CheckResult('labels', 5, 0, 'warn_max_count')])
    _, overall = v.run_validation()
    assert overall == 'PASS'


def test_a_real_failure_still_fails_the_run(monkeypatch):
    for name in ('check_fk_completeness', 'check_quality_cleanup', 'check_derived_columns',
                 'check_type_parsing', 'check_row_counts', 'check_identity_integrity'):
        monkeypatch.setattr(v, name, lambda conn: [CheckResult('ok', 0, 0, 'max_count')])
    monkeypatch.setattr(v, 'check_stat_ingestion', lambda conn: [CheckResult('no stats', 3, 0, 'max_count')])
    monkeypatch.setattr(v, 'check_round_labels', lambda conn: [CheckResult('labels', 0, 0, 'warn_max_count')])
    _, overall = v.run_validation()
    assert overall == 'FAIL'


# ---------------------------------------------------------------------------
# The committed exceptions file
# ---------------------------------------------------------------------------

def test_the_committed_exceptions_file_is_well_formed():
    exc = load_round_label_exceptions()
    assert set(exc.values()) == {'short-rounds-repair', 'ufcstats-no-round-data', 'ufcstats-rematch-ids'}
    assert '2CR5W0' in exc and 'a1db4c91' in exc


def test_a_crash_exits_2_so_it_is_not_read_as_mismatches(monkeypatch):
    def boom():
        raise RuntimeError('database unreachable')
    monkeypatch.setattr(v, 'round_labels_report', boom)
    monkeypatch.setattr('sys.argv', ['validate_etl.py', '--round-labels'])
    with pytest.raises(SystemExit) as exit_:
        v.main()
    assert exit_.value.code == 2
