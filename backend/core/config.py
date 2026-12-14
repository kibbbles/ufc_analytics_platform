"""core/config.py — Application configuration via Pydantic BaseSettings.

Loads environment variables from .env (and the OS environment).
Import `settings` from this module wherever configuration is needed.

Usage:
    from core.config import settings

    db_url = settings.database_url
    if settings.is_production:
        ...
"""

from __future__ import annotations

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# .env lives in the project root (one level above backend/)
_ENV_FILE = Path(__file__).parent.parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Database
    database_url: str = ""
    # The chatbot's login, a role that can only SELECT. Unset, the chatbot
    # uses database_url.
    chat_database_url: str = ""
    # DB_MINIMAL_POOL=1 gives each engine one connection and no overflow,
    # instead of up to 30, so a process holds at most two. Set by
    # scripts/check-pipeline.sh and backend/tests, whose runs share the
    # Supabase pooler's 15-client session limit with each other and with
    # production. Production leaves it unset.
    db_minimal_pool: bool = False
    # SKIP_CACHE_WARMUP=1 skips the startup cache warm-up; each cache is then
    # built on its first request instead, as after a failed warm-up. Set by
    # scripts/check-pipeline.sh and backend/tests, so the warm-up's queries never
    # run beside a test's. Production leaves it unset.
    skip_cache_warmup: bool = False

    # Supabase REST API
    supabase_url: str = ""
    supabase_anon_key: str = ""

    # The Odds API (task 27)
    odds_api_key: str = ""

    # Groq AI (task 30 — text-to-SQL chat)
    groq_api_key: str = ""

    # Live fight-night results (backend/live). The URL templates take {fmid}
    # (UFC.com event id) and {date} (YYYYMMDD); point them, and the clock, at
    # live/replay/server.py to replay an event locally.
    live_ufc_feed_url: str = "https://d29dxerjsp82wz.cloudfront.net/api/v3/event/live/{fmid}.json"
    live_espn_scoreboard_url: str = "https://site.api.espn.com/apis/site/v2/sports/mma/ufc/scoreboard?dates={date}"
    live_clock_url: str = ""          # empty: real time. Set: GET it for {"now": ISO} (replay only)
    live_cache_seconds: float = 5     # /live response cache per event
    live_fast_poll_seconds: float = 10  # poll interval while a card is under way; 0: once a minute
    # How long a UFC.com result waits for ESPN to post its winner before it
    # shows, labeled not cross-checked. On Dec 5 2026 ESPN was never more than
    # one one-minute poll behind UFC.com's result, so 180 covered every bout.
    live_espn_wait_seconds: float = 180
    # When a bout counts as final: "result" as soon as UFC.com's result field
    # is complete, "final" only once UFC.com also marks the bout Final.
    live_reveal_gate: str = "result"
    # Whether GET /live/events/{id} answers. Off (shadow mode): it returns 404
    # and the site shows the card exactly as without live results, while the
    # poller still writes the live_ tables for comparison.
    live_public: bool = False
    # Empty: the poller uses the public schema, like the rest of the app. Set
    # (e.g. "live_e2e"): the poller reads and writes only that schema, its own
    # copy of upcoming_* and the live_ tables (live/replay/e2e_schema.py), for
    # a deployed end-to-end test that cannot touch production rows.
    live_db_schema: str = ""

    # Application
    environment: str = "development"
    log_level: str = "DEBUG"

    # CORS — list of allowed origins for the React frontend
    allowed_origins: list[str] = [
        "http://localhost:5173",   # Vite dev server
        "http://localhost:3000",   # CRA fallback
    ]

    @field_validator("log_level", mode="before")
    @classmethod
    def _uppercase_log_level(cls, v: str) -> str:
        return v.upper()

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


# Singleton — import this everywhere
settings = Settings()
