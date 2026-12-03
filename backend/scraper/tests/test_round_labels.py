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
    CheckResult, load_stats_exceptions, round_label_mismatches, stats_status,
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
# stats_status: the shared check, against a fake connection
# ---------------------------------------------------------------------------

class _Conn:
    """fight_stats rows, plus fights as {fight_id: finish round}; a None finish means no result row."""

    def __init__(self, stat_rows, fights):
        self.stat_rows = stat_rows
        self.meta = [SimpleNamespace(fight_id=f, finish_round=r, has_result=r is not None,
                                     bout='X vs. Y', date_proper=date(2026, 1, 1))
                     for f, r in fights.items()]

    def execute(self, sql):
        rows = self.stat_rows if 'FROM fight_stats' in sql.text else self.meta
        return SimpleNamespace(fetchall=lambda: rows)


HEADER = 'fight_id,check,reason,detail\n'


@pytest.fixture()
def exceptions(tmp_path):
    def write(body):
        p = tmp_path / 'exceptions.csv'
        p.write_text(HEADER + body, encoding='utf-8')
        return str(p)
    return write


def _ids(items):
    return [m.fight_id for m in items]


def test_the_exceptions_file_excuses_listed_fights_only(exceptions):
    conn = _Conn(_fight('SHORT', ['1', '2']) + _fight('NEW', ['2', '4']) + _fight('OK', ['1']),
                 {'SHORT': '3', 'NEW': '2', 'OK': '1'})
    st = stats_status(conn, exceptions('SHORT,round-labels,short-rounds-repair,x\n'))
    assert _ids(st.labels_unexpected) == ['NEW'] and _ids(st.labels_excused) == ['SHORT']
    assert st.labels_now_ok == [] and st.error is None and not st.clean


def test_the_early_null_rows_are_excused_without_error(exceptions):
    conn = _Conn([('a1db4c91', None, None), ('a1db4c91', None, None)], {'a1db4c91': '1'})
    st = stats_status(conn, exceptions('a1db4c91,round-labels,ufcstats-no-round-data,x\n'))
    assert st.labels_unexpected == [] and _ids(st.labels_excused) == ['a1db4c91']
    assert st.error is None and st.clean


def test_a_repaired_label_exception_is_listed_for_removal(exceptions):
    conn = _Conn(_fight('FIXED', ['1', '2', '3']), {'FIXED': '3'})
    st = stats_status(conn, exceptions('FIXED,round-labels,short-rounds-repair,x\n'))
    assert st.labels_now_ok == ['FIXED'] and st.clean


# Missing stats -------------------------------------------------------------

def test_a_fight_with_a_result_and_no_stats_warns(exceptions):
    conn = _Conn(_fight('OK', ['1']), {'OK': '1', 'EMPTY': '3'})
    st = stats_status(conn, exceptions(''))
    assert _ids(st.missing_unexpected) == ['EMPTY'] and not st.clean
    assert st.missing_unexpected[0].line() == '`EMPTY` 2026-01-01 X vs. Y - a result but no fight_stats rows'


def test_a_fight_without_a_result_is_not_missing_stats(exceptions):
    # A card listed but not yet fought, or the rematch whose result points elsewhere.
    st = stats_status(_Conn([], {'NORESULT': None}), exceptions(''))
    assert st.missing_unexpected == [] and st.clean


def test_missing_stats_exceptions_excuse_and_then_ask_to_be_removed(exceptions):
    conn = _Conn(_fight('FILLED', ['1']), {'EMPTY': '1', 'FILLED': '1'})
    st = stats_status(conn, exceptions('EMPTY,missing-stats,short-rounds-repair,x\n'
                                       'FILLED,missing-stats,short-rounds-repair,x\n'))
    assert _ids(st.missing_excused) == ['EMPTY'] and st.missing_now_ok == ['FILLED'] and st.clean


def test_an_exception_excuses_only_its_own_check(exceptions):
    # Excused for missing stats, but once rows arrive they must still be labelled right.
    conn = _Conn(_fight('F', ['2', '4']), {'F': '2'})
    st = stats_status(conn, exceptions('F,missing-stats,short-rounds-repair,x\n'))
    assert _ids(st.labels_unexpected) == ['F'] and st.missing_now_ok == ['F']


# A broken exceptions file --------------------------------------------------

@pytest.mark.parametrize('body, why', [
    ('F,round-labels,,x\n', 'required'),
    ('F,round-labels,a,x\nF,round-labels,b,x\n', 'twice'),
    ('F,labels,a,x\n', 'unknown check'),
])
def test_a_broken_exceptions_file_excuses_nothing_and_says_why(exceptions, body, why):
    conn = _Conn(_fight('F', ['1', '2']), {'F': '3', 'EMPTY': '1'})
    st = stats_status(conn, exceptions(body))
    assert why in st.error and not st.clean
    assert _ids(st.labels_unexpected) == ['F'] and _ids(st.missing_unexpected) == ['EMPTY']


def test_the_same_fight_may_be_listed_once_per_check(exceptions):
    conn = _Conn([], {'F': '1'})
    st = stats_status(conn, exceptions('F,round-labels,a,x\nF,missing-stats,a,x\n'))
    assert st.error is None and _ids(st.missing_excused) == ['F']


def test_a_missing_exceptions_file_excuses_nothing(tmp_path):
    conn = _Conn(_fight('F', ['1', '2']), {'F': '3'})
    st = stats_status(conn, str(tmp_path / 'absent.csv'))
    assert st.error and len(st.labels_unexpected) == 1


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
    exc = load_stats_exceptions()
    assert set(exc['round-labels'].values()) == {'short-rounds-repair', 'ufcstats-no-round-data', 'ufcstats-rematch-ids'}
    assert set(exc['missing-stats'].values()) == {'short-rounds-repair', 'ufcstats-rematch-ids'}
    assert '2CR5W0' in exc['round-labels'] and 'a1db4c91' in exc['round-labels']
    assert '0982OF' in exc['missing-stats'] and 'ec1bda9a' in exc['missing-stats']


def test_a_crash_exits_2_so_it_is_not_read_as_mismatches(monkeypatch):
    def boom():
        raise RuntimeError('database unreachable')
    monkeypatch.setattr(v, 'round_labels_report', boom)
    monkeypatch.setattr('sys.argv', ['validate_etl.py', '--round-labels'])
    with pytest.raises(SystemExit) as exit_:
        v.main()
    assert exit_.value.code == 2
