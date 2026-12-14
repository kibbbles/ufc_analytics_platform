"""
The chat assistant runs SQL written by a model from user text. These tests hand
the endpoint hostile SQL as if the model had written it - no Groq call - and
check it runs read-only and time-boxed against the real database.

Every write probe is WHERE false and the session never commits, so even with
the guard gone these tests cannot change data - they fail instead.

Run from backend/:
    pytest tests/test_chat_sql_guard.py -v
"""

import os
import sys
from types import SimpleNamespace

import pytest
from sqlalchemy import text

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from api.v1.endpoints import chat as chat_module  # noqa: E402
from api.v1.endpoints.chat import ChatRequest  # noqa: E402
import time  # noqa: E402

from db.database import engine, read_engine  # noqa: E402


def _model_writes(sql):
    """A stand-in client whose first completion is the given SQL."""
    def complete(client, messages, temperature, budget):
        content = sql if len(complete.calls) == 0 else "answer"
        complete.calls.append(messages)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
    complete.calls = []
    return complete


@pytest.fixture
def ask(monkeypatch, close_idle):
    monkeypatch.setattr(chat_module, "_get_groq_client", lambda: object())

    def run(sql):
        monkeypatch.setattr(chat_module, "_complete", _model_writes(sql))
        close_idle()  # the chatbot opens its own connection
        return chat_module.chat(ChatRequest(question="anything"))
    return run


def _fight_results_count():
    with engine.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM fight_results")).scalar()


# Writes wrapped in a SELECT, so they return rows. A bare DELETE errors on
# reading its (absent) result rows whether or not the guard is there, which
# made an earlier version of this test pass with the guard removed. WHERE false
# keeps these harmless even then.
@pytest.mark.parametrize("sql", [
    "WITH d AS (DELETE FROM fight_results WHERE false RETURNING 1) SELECT COUNT(*) FROM d",
    "WITH u AS (UPDATE fight_results SET \"METHOD\" = \"METHOD\" WHERE false RETURNING 1) "
    "SELECT COUNT(*) FROM u",
])
def test_model_written_writes_are_refused(ask, sql):
    before = _fight_results_count()

    resp = ask(sql)

    assert resp.status == "error"
    assert _fight_results_count() == before


def test_slow_model_written_query_is_cut_off(ask):
    resp = ask("SELECT pg_sleep(7)")

    assert resp.status == "error"


def test_ordinary_select_still_answers(ask):
    resp = ask("SELECT COUNT(*) AS fights FROM fight_results")

    assert resp.status == "ok"


def test_prose_instead_of_sql_never_reaches_the_database(ask):
    # gpt-oss-120b once answered a record question with a sentence.
    resp = ask("I'm sorry, but I can't find that fighter.")

    assert resp.status == "error"
    assert resp.sql is None


# A second statement after COMMIT used to run outside the read-only
# transaction and its 5 s limit (2026-12-01). pg_sleep(7) would only finish
# if it ran with no limit, so a fast error means the string was refused.
@pytest.mark.parametrize("sql", [
    "SELECT 1; COMMIT; SELECT pg_sleep(7)",
    "SELECT 1; SELECT pg_sleep(7)",
    # Postgres ends this string at the backslash; a client-side parser that
    # reads \' as an escaped quote would see one statement.
    r"SELECT 'a\'; COMMIT; SELECT pg_sleep(7) --'",
])
def test_a_second_statement_is_refused(ask, sql):
    started = time.monotonic()

    resp = ask(sql)

    assert resp.status == "error"
    assert time.monotonic() - started < 5


def test_session_settings_never_reach_the_api_connections(ask):
    # Together with the COMMIT escape, this left a pooled API connection
    # writable for the requests after it.
    for sql in [
        "SELECT set_config('default_transaction_read_only', 'off', false) AS x",
        "SELECT 1; COMMIT; SELECT set_config('default_transaction_read_only', 'off', false) AS x",
    ]:
        ask(sql)
    for _ in range(3):
        with read_engine.connect() as conn:
            assert conn.execute(text("SHOW default_transaction_read_only")).scalar() == "on"


def test_like_patterns_still_answer(ask):
    # The model writes ILIKE '%name%' all the time; % must reach Postgres as is.
    resp = ask("""SELECT "LAST" FROM fighter_details WHERE "LAST" ILIKE '%jones%' LIMIT 1""")

    assert resp.status == "ok"


def test_chat_answers_never_carry_em_dashes():
    from api.v1.endpoints.chat import ChatResponse
    assert ChatResponse(answer="Poirier vs Gaethje — Poirier favored", status="ok").answer == \
        "Poirier vs Gaethje, Poirier favored"
    assert ChatResponse(answer="2020—21", status="ok").answer == "2020-21"
