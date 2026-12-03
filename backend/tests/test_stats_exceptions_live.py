"""
The round-label and missing-stats checks against the live database (read-only).

Today's data has known gaps: fights awaiting the short-rounds repair, 1994-1998
fights UFCStats has no round data for, and the 1997 Sakuraba vs. Silveira
rematch. With scraper/stats_exceptions.csv the check must pass; with an empty
exceptions file it must report every one of those gaps. This runs the same
command Daily Pipeline Health runs.

    cd backend && pytest tests/test_stats_exceptions_live.py -v
"""

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent


def _check(*args):
    return subprocess.run(
        [sys.executable, 'scraper/validate_etl.py', '--round-labels', *args],
        cwd=BACKEND, capture_output=True, text=True, timeout=300)


def test_todays_data_passes_with_the_exceptions_file():
    r = _check()
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'Every fight with stats is labelled 1 to its finish round.' in r.stdout
    assert 'Every fight with a result has round stats.' in r.stdout


def test_todays_data_warns_without_exceptions(tmp_path):
    empty = tmp_path / 'none.csv'
    empty.write_text('fight_id,check,reason,detail\n', encoding='utf-8')
    r = _check('--exceptions', str(empty))
    assert r.returncode == 1, r.stdout + r.stderr
    out = r.stdout
    labels, missing = out.split('### Fights with a result but no stats')
    assert '`2CR5W0`' in labels and '`2750ac58`' in labels        # short rounds, the rematch
    assert '`0982OF`' in missing and '`ec1bda9a`' in missing      # an empty finish, the rematch
    assert 'Exceptions file unreadable' not in out
