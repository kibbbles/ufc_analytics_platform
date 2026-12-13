"""check_pipeline_health.py fails when a fight is counted twice.

A fight with a frozen pre-fight prediction must not also carry a backfill
prediction: the scorecard's backtest section reads backfill rows without
deduplicating, which is how UFC 332 was counted twice until 2026-12-13.
"""

from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import scraper.check_pipeline_health as health


def _engine(cards, duplicates):
    """An engine whose connection answers the cards query, then the duplicates query."""
    conn = MagicMock()
    conn.execute.side_effect = [
        MagicMock(fetchall=MagicMock(return_value=cards)),
        MagicMock(fetchall=MagicMock(return_value=duplicates)),
    ]
    engine = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    return engine


def _dup(fight_id):
    return SimpleNamespace(fight_id=fight_id, event_name="UFC 332: Silva vs. Wang",
                           event_date=date(2026, 10, 3))


def test_healthy_when_no_card_is_waiting_and_no_fight_is_doubled(capsys):
    with patch.object(health, "engine", _engine([], [])):
        assert health.main() == 0
    assert "no fight is counted twice" in capsys.readouterr().out


def test_fails_and_names_each_fight_with_both_rows(capsys):
    with patch.object(health, "engine", _engine([], [_dup("AAAA1111"), _dup("BBBB2222")])):
        assert health.main() == 1
    out = capsys.readouterr().out
    assert out.count("FAIL") == 2
    assert "AAAA1111" in out and "BBBB2222" in out
    assert "2 fight(s) with both a pre-fight archive and a backfill row" in out


def test_archive_failure_still_fails_without_duplicates(capsys):
    card = SimpleNamespace(event_name="UFC Test", date_proper=date(2026, 12, 5), archived=0, waiting=3)
    with patch.object(health, "engine", _engine([card], [])):
        assert health.main() == 1
    assert "none archived" in capsys.readouterr().out


def test_duplicate_query_requires_both_sources():
    sql = " ".join(health.DUPLICATE_SOURCES_SQL.split())
    assert "prediction_source = 'pre_fight_archive') > 0" in sql
    assert "prediction_source = 'backfill') > 0" in sql
    assert "GROUP BY pp.fight_id" in sql
