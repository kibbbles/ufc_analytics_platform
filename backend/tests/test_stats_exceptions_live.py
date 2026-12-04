"""
The round-label, missing-stats and dob checks against the live database (read-only).

These test the check's logic on real data, never the state of the data: they
must pass whether the data has no gaps or many. Whether today's data is clean
is Daily Pipeline Health's job; asserting it here would make every push fail
the day a real warning appears, and naming today's gaps would make every push
fail the day they are repaired.

  - The missing-stats and dob checks find exactly what a direct SQL query finds,
    so each fails if its detection is switched off while any such row exists.
  - With an empty exceptions file, everything the committed file excuses is
    reported instead, and nothing is excused.
  - The command Daily Pipeline Health runs lists each of those under the right
    heading, and exits 1 exactly when there is something to report.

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

HEADER = 'id,check,reason,detail\n'


@pytest.fixture
def conn():
    # scraper/tests/conftest.py replaces db.database with a stub. Run in the same
    # pytest process, these tests would get it and pass without reading anything.
    with engine.connect() as c:
        assert c.execute(text('SELECT 1')).scalar() == 1, \
            'db.database is stubbed: run backend/tests on its own, not with scraper/tests'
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


def test_dob_finds_exactly_what_sql_finds(conn, empty):
    # Postgres parses the text the way ETL phase 3 does. Text that is not a date
    # would make TO_DATE raise, so the SQL side only parses the well-formed rows
    # and the check's own "not a date" rows are compared separately.
    well_formed = r"^\s*[A-Za-z]{3}\s+\d{1,2},\s+\d{4}\s*$"
    expected = set(conn.execute(text(rf'''
        SELECT COALESCE(fighter_id, id) FROM fighter_tott
        WHERE ("DOB" ~ '{well_formed}'
               AND dob_date IS DISTINCT FROM TO_DATE(REGEXP_REPLACE(TRIM("DOB"), '\s+', ' ', 'g'), 'Mon DD, YYYY'))
           OR (COALESCE(TRIM("DOB"), '') IN ('', '--') AND dob_date IS NOT NULL)
    ''')).scalars())
    malformed = set(conn.execute(text(rf'''
        SELECT COALESCE(fighter_id, id) FROM fighter_tott
        WHERE COALESCE(TRIM("DOB"), '') NOT IN ('', '--') AND "DOB" !~ '{well_formed}'
    ''')).scalars())
    st = stats_status(conn, empty)
    found = _ids(st.dob_unexpected)
    assert found - malformed == expected - malformed
    assert {m.fighter_id for m in st.dob_unexpected if m.problem == 'the text is not a date'} <= malformed


def test_without_exceptions_every_excused_fight_is_reported(conn, empty):
    committed, bare = stats_status(conn), stats_status(conn, empty)
    assert committed.error is None and bare.error is None
    assert _ids(bare.labels_unexpected) == _ids(committed.labels_unexpected) | _ids(committed.labels_excused)
    assert _ids(bare.missing_unexpected) == _ids(committed.missing_unexpected) | _ids(committed.missing_excused)
    assert _ids(bare.dob_unexpected) == _ids(committed.dob_unexpected) | _ids(committed.dob_excused)
    assert not bare.labels_excused and not bare.missing_excused and not bare.dob_excused


def test_the_pipeline_health_command_reports_under_each_heading(empty, close_idle):
    with engine.connect() as c:
        bare = stats_status(c, empty)
    close_idle()  # the subprocess opens its own connections
    r = subprocess.run(
        [sys.executable, 'scraper/validate_etl.py', '--round-labels', '--exceptions', empty],
        cwd=BACKEND, capture_output=True, text=True, timeout=300)
    assert r.returncode == (0 if bare.clean else 1), r.stdout + r.stderr
    sections = {}
    for chunk in r.stdout.split('### ')[1:]:
        title, _, body = chunk.partition('\n')
        sections[title] = body
    assert list(sections) == ['Round labels not exactly 1 to the finish round',
                              'Fights with a result but no stats',
                              "Dates of birth that don't match the DOB text"]
    labels, missing, dob = sections.values()
    for fid in _ids(bare.labels_unexpected):
        assert f'`{fid}`' in labels
    for fid in _ids(bare.missing_unexpected):
        assert f'`{fid}`' in missing
    for fid in _ids(bare.dob_unexpected):
        assert f'`{fid}`' in dob
