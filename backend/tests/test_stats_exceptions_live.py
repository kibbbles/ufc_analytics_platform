"""
The round-label and missing-stats checks against the live database (read-only).

These test the check's logic on real data, never the state of the data: they
must pass whether the data has no gaps or many. Whether today's data is clean
is Daily Pipeline Health's job; asserting it here would make every push fail
the day a real warning appears, and naming today's gaps would make every push
fail the day they are repaired.

  - The missing-stats check finds exactly the fights a direct SQL query finds,
    so it fails if the detection is switched off while any such fight exists.
  - With an empty exceptions file, every fight the committed file excuses is
    reported instead, and nothing is excused.
  - The command Daily Pipeline Health runs lists each of those fights under the
    right heading, and exits 1 exactly when there is something to report.

    cd backend && pytest tests/test_stats_exceptions_live.py -v
"""

import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
from db.database import engine  # noqa: E402
from scraper.validate_etl import stats_status  # noqa: E402

HEADER = 'fight_id,check,reason,detail\n'


@pytest.fixture(scope='module')
def conn():
    with engine.connect() as c:
        yield c


@pytest.fixture(scope='module')
def empty(tmp_path_factory):
    p = tmp_path_factory.mktemp('exc') / 'none.csv'
    p.write_text(HEADER, encoding='utf-8')
    return str(p)


def _ids(items):
    return {m.fight_id for m in items}


def test_missing_stats_finds_exactly_what_sql_finds(conn, empty):
    expected = set(conn.execute(text('''
        SELECT DISTINCT fr.fight_id FROM fight_results fr
        WHERE NOT EXISTS (SELECT 1 FROM fight_stats fs WHERE fs.fight_id = fr.fight_id)
    ''')).scalars())
    st = stats_status(conn, empty)
    assert _ids(st.missing_unexpected) == expected


def test_without_exceptions_every_excused_fight_is_reported(conn, empty):
    committed, bare = stats_status(conn), stats_status(conn, empty)
    assert committed.error is None and bare.error is None
    assert _ids(bare.labels_unexpected) == _ids(committed.labels_unexpected) | _ids(committed.labels_excused)
    assert _ids(bare.missing_unexpected) == _ids(committed.missing_unexpected) | _ids(committed.missing_excused)
    assert not bare.labels_excused and not bare.missing_excused


def test_the_pipeline_health_command_reports_under_both_headings(conn, empty):
    bare = stats_status(conn, empty)
    r = subprocess.run(
        [sys.executable, 'scraper/validate_etl.py', '--round-labels', '--exceptions', empty],
        cwd=BACKEND, capture_output=True, text=True, timeout=300)
    assert r.returncode == (0 if bare.clean else 1), r.stdout + r.stderr
    labels, missing = r.stdout.split('### Fights with a result but no stats')
    assert '### Round labels not exactly 1 to the finish round' in labels
    for fid in _ids(bare.labels_unexpected):
        assert f'`{fid}`' in labels
    for fid in _ids(bare.missing_unexpected):
        assert f'`{fid}`' in missing
