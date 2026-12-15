# UFC Analytics Platform

## Project Overview
Full-stack web application providing ML-powered UFC fight analytics with interactive visualizations.
Built to demonstrate production-level data science and software engineering skills.

## Technical Architecture

### Backend Stack
- **Framework:** FastAPI 0.115.5
- **Database:** PostgreSQL (Supabase for deployment)
- **ML Libraries:** scikit-learn, XGBoost, pandas, numpy
- **API Documentation:** Automatic OpenAPI/Swagger generation at `/docs`
- **Authentication:** None required (public analytics platform)
- **Middleware:** CORS, RequestID (X-Request-ID header), Timing (logs per-request duration)
- **Logging:** Structured JSON via python-json-logger, rotating file handler (`logs/app.log`)
- **Server:** Uvicorn (dev, `run_dev.py`) / Gunicorn + UvicornWorker (prod, `gunicorn.conf.py`)
- **Hosting:** Google Cloud Run (`kabes-maybes-api`, `us-central1`, `min-instances=1`); auto-deploys via `deploy-backend.yml` on push to `main`

### Frontend Stack
- **Framework:** React 19 with TypeScript 5.9 (Vite scaffold)
- **Visualization:** Recharts for standard charts, D3.js for custom visualizations
- **State Management:** React Context API + useReducer
- **Styling:** Tailwind CSS v4 (CSS-first — `@import "tailwindcss"` + `@theme` block; no `tailwind.config.js`)
- **HTTP Client:** Axios for API communication
- **Routing:** React Router v6 (`createBrowserRouter`, all pages lazy-loaded)

**Dev commands:**
```bash
cd frontend && npm run dev        # start dev server (port 3000, proxies /api → :8000)
cd frontend && npm run build      # production build
cd frontend && npm run type-check # TypeScript check (no emit)
cd frontend && npm run lint       # ESLint
cd frontend && npm run format     # Prettier
```

**Frontend file structure:**
```
frontend/src/
├── components/
│   ├── common/          # LoadingSpinner, RouteGuard
│   ├── layout/          # ThemeProvider, Layout, Header
│   └── features/        # feature-specific components
├── hooks/               # useDarkMode, useApi, useDebounce
├── pages/               # One file per route (lazy-loaded)
├── router/              # index.tsx — createBrowserRouter
├── services/            # Axios instances + API service classes
├── store/               # Context + reducers
├── types/               # Shared TypeScript interfaces
└── utils/               # Pure helpers
```

**Path aliases** (configured in `tsconfig.app.json` + `vite.config.ts`):
`@/` → `src/`, `@components/` → `src/components/`, `@pages/`, `@hooks/`, `@services/`, `@store/`, `@types/`, `@utils/`

### Data Pipeline
- **Source:** UFCStats.com — 802 events, 9,050 fights, 4,528 fighters (as of 2026-12-13)
- **Processing:** Python pandas for cleaning and feature engineering
- **Storage:** PostgreSQL with SQLAlchemy ORM
- **Updates:** Automated weekly scraping optimized for UFC event schedule

## Database & Data Status

### Supabase Database Connection
**Project**: mklpmbqpegbsistkoskm.supabase.co
**Access Methods**:
1. **SQL Editor**: https://supabase.com/dashboard/project/mklpmbqpegbsistkoskm/sql
2. **Python (SQLAlchemy)**: Via `DATABASE_URL` in `.env`
3. **Direct Connection**: see `DATABASE_URL` in `.env` (never commit credentials)

### Quick Database Query Examples
```python
# From backend directory
from db.database import SessionLocal
from sqlalchemy import text

session = SessionLocal()
result = session.execute(text("SELECT COUNT(*) FROM fighter_details"))
print(f"Total fighters: {result.scalar()}")
session.close()
```

### Current Data Status
- **Current State** (2026-12-13; grows weekly): 802 events, 4,528 fighters, 9,050 fight results, 42,092 fight stats
- **Validation**: Petr Yan verified with correct 16 UFC fights (12W-4L)
- **Date Range**: 1993-11-12 (UFC 1: The Beginning) to 2026-12-12 (UFC 335: Oliveira vs. Lopes)
- **Foreign Keys**: ✅ All relationships populated (99.75%+ coverage)
- **Typed columns**: fight_stats (sig_str_landed, ctrl_seconds, kd_int, etc.), fight_results (fight_time_seconds, total_fight_time_seconds), fighter_tott (height_inches, weight_lbs, reach_inches, dob_date)
- **Derived columns**: fight_results.weight_class, is_title_fight, is_interim_title, is_bmf (BMF belt, never a title fight), is_championship_rounds

### FastAPI Backend

**Entry point:** `cd backend && python run_dev.py` (dev) or `gunicorn api.main:app -c gunicorn.conf.py` (prod)

**All routes:**
```
GET  /health                                        liveness check
GET  /health/db                                     DB readiness (503 on failure)
GET  /health/ready                                  startup check
GET  /api/v1/fighters                               paginated list (?search= ?page= ?page_size=)
GET  /api/v1/fighters/{id}                          full profile + tott + record
GET  /api/v1/fights                                 paginated list (filters: event_id, fighter_id, weight_class, method)
GET  /api/v1/fights/search                          search all fights, with prediction data where it exists
GET  /api/v1/fights/{id}                            fight detail + round-by-round stats
GET  /api/v1/events                                 paginated list (?year=)
GET  /api/v1/events/{id}                            event + fight card
GET  /api/v1/analytics/style-evolution              finish rates + output metrics by year (?weight_class=)
GET  /api/v1/analytics/fighter-endurance/{id}       round-by-round performance profile
GET  /api/v1/analytics/betting-insights/picks       settled live picks with odds; the page computes strategies from them
GET  /api/v1/upcoming/events                        list upcoming events (ordered by date ASC)
GET  /api/v1/upcoming/events/{id}                   event card + fight list + pre-computed predictions + pre-fight traits
GET  /api/v1/upcoming/bouts                          every predicted upcoming bout, for the odds calculator
GET  /api/v1/upcoming/fights/{id}                   single fight prediction + full feature differentials
GET  /api/v1/upcoming/fights/{id}/breakdown         style percentiles + the model's stored reasons
GET  /api/v1/past-predictions                       model scorecard — summary + recent outcomes
GET  /api/v1/past-predictions/stats                 accuracy by conviction bucket and weight class
GET  /api/v1/past-predictions/events                paginated past events with per-event accuracy
GET  /api/v1/past-predictions/events/{id}           all predictions for a specific past event, with odds_a/odds_b
GET  /api/v1/live/events/{id}                       fight-night state of a card (sections, statuses, provisional results)
GET  /api/v1/past-predictions/fights                fight-level search across all past predictions
GET  /api/v1/past-predictions/fights/{id}           single past prediction by fight ID
GET  /api/v1/past-predictions/fights/{id}/breakdown style as of the bout date + stored reasons of the model that made the pick
POST /api/v1/chat                                   natural-language Q&A (Groq/gpt-oss-120b → SQL → answer)
```

**Key files:**
- `backend/api/main.py` — app, middleware, exception handlers
- `backend/api/dependencies.py` — `get_db()` session dependency
- `backend/core/config.py` — settings singleton (`from core.config import settings`)
- `backend/core/middleware.py` — RequestIDMiddleware, TimingMiddleware
- `backend/schemas/` — Pydantic v2 schemas for all endpoints

### ETL Pipeline
Post-scrape cleanup runs automatically via GitHub Actions after each weekly scrape.

**Scripts**:
- `backend/scraper/post_scrape_clean.py` — orchestrates all 4 ETL phases in sequence
- `backend/scraper/validate_etl.py` — post-ETL data quality validation; exits 1 if thresholds not met
- `backend/scraper/reports/` — JSON validation reports (archived as GitHub Actions artifacts)

**Phases**:
1. FK Resolution — fighter_a/b_id, winner/loser FKs, fight_stats.fighter_id
2. Quality Cleanup — NULL out `--` placeholders, strip METHOD trailing spaces
3. Type Parsing — parse "X of Y" strikes, CTRL time, height/weight/reach, fight time
4. Derived Columns — weight_class, is_title_fight, is_interim_title, is_championship_rounds

**Run manually**:
```bash
python backend/scraper/post_scrape_clean.py           # all phases + validation
python backend/scraper/post_scrape_clean.py --phase 2 # single phase, no validation
python backend/scraper/post_scrape_clean.py --dry-run  # preview without DB changes
python backend/scraper/validate_etl.py                # standalone validation
```

### Available Scrapers
- `backend/scraper/live_scraper.py` — Active scraper; writes to all 6 tables (events, fights, results, stats, fighter profiles, tott)
- `backend/scraper/upcoming_scraper.py` — Scrapes UFCStats /upcoming, stores in upcoming_events/upcoming_fights/upcoming_predictions tables
- `backend/scraper/run_upcoming.py` — Entry point for upcoming scraper
- `backend/scraper/espn_upcoming.py` - ESPN fallback, run by run_upcoming.py only when the UFCStats upcoming scrape fails.
  It refreshes the cards we already list (never creates an event), matches fighters at run time on exact name plus date of birth, stores no link, and the run still exits 1.
- `backend/scraper/compute_past_predictions.py` — Retroactive scorecard backfill (prediction_source='backfill')
- `backend/scraper/archive_completed_predictions.py` — Freezes pre-fight prediction snapshots before ETL runs (prediction_source='pre_fight_archive')
- `backend/scraper/bulk_scrape_career_stats.py` — Career stats scraper (manual use)
- `backend/scraper/bulk_scrape_physical_stats.py` — Physical stats scraper (manual use)

## Database Schema

```sql
-- Core historical tables
event_details (802 rows)
    id VARCHAR(8) PRIMARY KEY,
    "EVENT" TEXT,
    "URL" TEXT,
    date_proper DATE,
    "LOCATION" TEXT

fighter_details (4,528 rows)
    id VARCHAR(8) PRIMARY KEY,
    "FIRST" TEXT,
    "LAST" TEXT,
    "NICKNAME" TEXT,
    "URL" TEXT

fight_details (9,050 rows)
    id VARCHAR(8) PRIMARY KEY,
    "EVENT" TEXT,
    "BOUT" TEXT,  -- Format: "Fighter A vs. Fighter B"
    "URL" TEXT,
    event_id VARCHAR(8) REFERENCES event_details(id),
    fighter_a_id VARCHAR(8),
    fighter_b_id VARCHAR(8),
    fighter_a_url TEXT,  -- UFCStats profile URL, identity key for fighter_a_id (008; NULL on pre-008 rows)
    fighter_b_url TEXT

fight_results (9,050 rows)  -- ONE row per fight
    id VARCHAR(8) PRIMARY KEY,
    "EVENT" TEXT,
    "BOUT" TEXT,
    "OUTCOME" TEXT,  -- "W/L" or "L/W" (winner listed first)
    "WEIGHTCLASS" TEXT,
    "METHOD" TEXT,
    "ROUND" TEXT,
    "TIME" TEXT,
    event_id VARCHAR(8) REFERENCES event_details(id),
    fight_id VARCHAR(8) REFERENCES fight_details(id),
    fighter_id VARCHAR(8),      -- winner FK
    opponent_id VARCHAR(8),     -- loser FK
    fight_time_seconds INTEGER,
    total_fight_time_seconds INTEGER,
    weight_class TEXT,          -- derived
    is_title_fight BOOLEAN,     -- derived
    is_interim_title BOOLEAN,   -- derived
    is_bmf BOOLEAN,             -- derived: WEIGHTCLASS contains 'BMF' (migration 023)
    is_championship_rounds BOOLEAN  -- derived

fighter_tott (4,528 rows)  -- Tale of the Tape
    id VARCHAR(8) PRIMARY KEY,
    "FIGHTER" TEXT,
    "HEIGHT" TEXT, "WEIGHT" TEXT, "REACH" TEXT, "STANCE" TEXT, "DOB" TEXT,
    "URL" TEXT,
    fighter_id VARCHAR(8) REFERENCES fighter_details(id),
    height_inches FLOAT, weight_lbs FLOAT, reach_inches FLOAT,
    dob_date DATE

fight_stats (42,092 rows)  -- per fighter, per round
    id VARCHAR(8) PRIMARY KEY,
    "EVENT" TEXT, "BOUT" TEXT, "ROUND" TEXT,
    "FIGHTER" TEXT,       -- name only, no FK
    "KD" TEXT,
    "SIG.STR." TEXT,      -- Format: "17 of 37" (landed of attempted)
    "SIG.STR.%" TEXT,
    "TOTAL STR." TEXT,
    "TD" TEXT,            -- Takedowns: "0 of 2" format
    "TD%" TEXT, "SUB.ATT" TEXT, "REV." TEXT, "CTRL" TEXT,
    "HEAD" TEXT, "BODY" TEXT, "LEG" TEXT,
    "DISTANCE" TEXT, "CLINCH" TEXT, "GROUND" TEXT,
    event_id VARCHAR(8) REFERENCES event_details(id),
    fight_id VARCHAR(8) REFERENCES fight_details(id),
    fighter_id VARCHAR(8) REFERENCES fighter_details(id),
    sig_str_landed INT, sig_str_attempted INT, sig_str_pct FLOAT,
    kd_int INT, ctrl_seconds INT

-- Live upcoming tables
upcoming_events
    id VARCHAR(6) PRIMARY KEY,
    event_name TEXT, date_proper DATE, location TEXT,
    ufcstats_url TEXT UNIQUE,
    is_numbered BOOLEAN,
    scraped_at TIMESTAMPTZ

upcoming_fights
    id VARCHAR(6) PRIMARY KEY,
    event_id VARCHAR(6) REFERENCES upcoming_events(id),
    fighter_a_name TEXT, fighter_b_name TEXT,
    fighter_a_id TEXT REFERENCES fighter_details(id),  -- nullable
    fighter_b_id TEXT REFERENCES fighter_details(id),  -- nullable
    fighter_a_url TEXT, fighter_b_url TEXT,
    weight_class TEXT, is_title_fight BOOLEAN,
    is_bmf BOOLEAN,  -- BMF belt, never a title fight (migration 023)
    ufcstats_url TEXT,
    scraped_at TIMESTAMPTZ,
    UNIQUE(event_id, fighter_a_url, fighter_b_url)

upcoming_predictions
    id VARCHAR(6) PRIMARY KEY,
    fight_id VARCHAR(6) UNIQUE REFERENCES upcoming_fights(id),
    model_version TEXT,
    win_prob_a FLOAT, win_prob_b FLOAT,
    method_ko_tko FLOAT, method_sub FLOAT, method_dec FLOAT,
    features_json JSONB,
    feature_hash TEXT,
    predicted_at TIMESTAMPTZ

-- Model scorecard
past_predictions
    prediction_source: 'pre_fight_archive' | 'backfill'
    -- DISTINCT ON (fight_id) dedup prefers pre_fight_archive
    section_start_at, prediction_after_start, odds_after_start  -- migration 011
    explanation_json, explanation_status  -- migration 015: reasons of the model that made
                                          -- the pick, stored with it (also on upcoming_predictions)
scored_predictions  -- VIEW: past_predictions minus rows written after the
                    -- section started, odds blanked unless captured before it.
                    -- Every scorecard, ROI and Vegas query reads this, never the table.

-- Fight-night recordings (Phase 0, research only; nothing reads it at runtime)
live_feed_snapshots  -- record_live_feeds.py, migration 012
```

### Fighter Matching Logic (upcoming_scraper.py)
UFCStats event page cell[1] contains `<a href="http://ufcstats.com/fighter-details/XXXXX">`.
This URL matches `fighter_details."URL"` exactly.
Primary: `SELECT id FROM fighter_details WHERE "URL" = :ufcstats_url`
Fallback: fuzzy FIRST+LAST name match, only when the card gives no URL.
A URL with no match is a fighter not in the DB yet (usually a debut), never a name match - two fighters can share a name.
If no match: store fight with fighter_a_id/b_id = NULL, skip prediction.
Past-dated cards are purged only once archived; an unarchived prediction is kept 30 days (`PURGE_GRACE_DAYS`).
The ESPN fallback (`espn_upcoming.py`) never matches on a name alone either: exact name plus date of birth, decided at run time.
It writes a new bout with both fighters' stored UFCStats URLs in ESPN's corner order (the same as UFCStats' A/B order), so the next UFCStats run updates the row instead of deleting it.

### Relationship Status
- ✅ event_details ↔ fight_details via event_id (100%)
- ✅ event_details ↔ fight_results via event_id (100%)
- ✅ event_details ↔ fight_stats via event_id (100%)
- ✅ fight_details ↔ fight_results via fight_id (100%)
- ✅ fight_details ↔ fight_stats via fight_id (100%)
- ✅ fighter_details ↔ fighter_tott via fighter_id (99.75%)
- ✅ fight_stats.fighter_id → fighter_details (99.8%+)
- ✅ fight_results.fighter_id / opponent_id → fighter_details (100%)

### Data Format Notes
- **Stats Format**: "X of Y" means X landed, Y attempted
- **Winner Logic**: In OUTCOME "W/L", first fighter in BOUT won
- **Coverage**: fight_stats covers nearly every fight since 1994 (2001-2014: 2,781 of 2,781; 1994-2000: 245 of 267 have strike counts)
- **Style Evolution views** (`mv_*` behind /analytics/style-evolution) filter to 2015+, so those charts start in 2015

### CRITICAL: fight_results Query Pattern
fight_results has ONE row per fight. `fighter_id` = winner, `opponent_id` = loser.
Querying only `WHERE fighter_id = :id` returns WINS ONLY — losses are invisible.

**Always use the OR pattern for full fight history:**
```sql
SELECT
    e.date_proper,
    fr."BOUT",
    fr."METHOD",
    (fr.fighter_id = fd.id) AS is_win
FROM fight_results fr
JOIN fighter_details fd ON fd.id = :fighter_id
JOIN event_details e ON e.id = fr.event_id
WHERE fr.fighter_id = fd.id OR fr.opponent_id = fd.id
ORDER BY e.date_proper
```
`get_fights_long_df()` in `backend/features/extractors.py` handles this correctly
via UNION ALL — training pipeline is unaffected. The OR pattern is only needed
for ad-hoc queries and API endpoints that return fighter history.

### Data Loading Procedure
**To reload database from Greko CSVs:**
```bash
cd backend/scraper
python load_greko_csvs.py          # Clear & load CSVs
# fix_foreign_key_columns.py (column types to VARCHAR(8)) was never committed; it is not in the repo
python populate_foreign_keys.py    # Populate relationships
python validate_greko_data.py      # Verify data integrity
python post_scrape_clean.py        # Run full ETL pipeline + validation
```

### Automation
```
Daily    02:37 UTC  → daily-keepalive       (keep Supabase alive)
Daily    06:23 UTC  → pipeline-health       (opens/closes a pipeline-failure issue: archiving, the
                                             last run of every pipeline workflow, and a week with
                                             no dispatched Friday, Saturday or Sunday run; round-label
                                             mismatches, fights with no stats and dob_date values
                                             that differ from the DOB text get their own
                                             round-labels issue and never block the pipeline - see
                                             backend/scraper/stats_exceptions.csv)

Friday   17:47 UTC  → upcoming-predictions  (Cloud Scheduler; same job as Saturday, lands before
                                             early Saturday cards)
Saturday 14:41 UTC  → upcoming-predictions  (Cloud Scheduler; scrape same-day card + section
                                             start times from UFC.com + pre-compute, then
                                             fetch Vegas odds; fights whose section has
                                             started are frozen, migration 011)

Sunday   13:43 UTC  → weekly-ufc-scraper    (Cloud Scheduler; scrape new completed events)
                    → post-scrape-clean     (ETL cleanup + archive pre-fight predictions;
                                             archive runs even when validation fails)
                    → feature-engineering   (rebuild training_data.parquet)
                    → retrain               (retrain + commit model artefacts [skip ci], start
                                             deploy-backend, then refresh section start times
                                             and recompute upcoming predictions with the new
                                             models)
                    → deploy-backend        (build + deploy updated image to Cloud Run)
Each step after the scraper starts only when the one before it succeeded.

Friday, Saturday and Sunday are started by Cloud Scheduler (dispatch-upcoming-fri,
dispatch-upcoming-sat, dispatch-scraper-sun;
project kabes-maybes, us-central1) through GitHub's workflow dispatch API, not by GitHub cron,
which ran them hours late. The jobs hold a fine-grained token (this repo, Actions read/write)
that expires yearly. pipeline-health flags a Friday, Saturday or Sunday with no dispatched run.

Push to main touching backend/ or the Docker files → deploy-backend
Push to main or a PR touching backend/, scripts/, .github/ → pipeline-check
                                            (scripts/check-pipeline.sh against live data;
                                            starts with ruff's pyflakes rules, ruff.toml)
Push to main or a PR touching frontend/ → frontend-checks (type-check, ESLint, Vitest)
```

**Before pushing pipeline changes:** `bash scripts/check-pipeline.sh` runs the ETL validation gate, the archive dry run, the health check and the scraper, scripts and backend test suites against the live DB (read-only, about 2 minutes).
The pre-push hook in `.githooks/` runs it automatically when backend, scripts or workflows change; enable once per clone with `git config core.hooksPath .githooks`.

## Hosting & Deployment

### Architecture
```
User's browser → Vercel — kabes-maybes.vercel.app (frontend) ✅ LIVE
                      ↓ API calls
                 Google Cloud Run — kabes-maybes-api (FastAPI, Docker, us-central1) ✅ LIVE
                      ↓ SQL
                 Supabase (PostgreSQL) ✅ LIVE
```

### Frontend — Vercel
- Auto-deploys on every push to `main`
- Root Directory: `frontend`
- Env var: `VITE_API_BASE_URL=https://kabes-maybes-api-417674442311.us-central1.run.app/api/v1`
- CORS regex in `main.py` covers all Vercel preview URLs: `kabes-maybes(-git-.*-kibbbles-projects)?\.vercel\.app`
- URL: `https://kabes-maybes.vercel.app` ✅ LIVE

### Backend — Google Cloud Run
- Project: `kabes-maybes` (GCP, `kabe.chin@gmail.com`)
- Service: `kabes-maybes-api`, region `us-central1`, `min-instances=1`
- Image: `us-central1-docker.pkg.dev/kabes-maybes/kabes-maybes/api:latest`
- Secrets via Google Cloud Secret Manager: `DATABASE_URL`, `ALLOWED_ORIGINS`
- Auto-deploys via `deploy-backend.yml` GitHub Actions on push to `main` (backend paths)
- URL: `https://kabes-maybes-api-417674442311.us-central1.run.app` ✅ LIVE
- Verify: `/health` → `{"status":"ok"}` | `/docs` → Swagger UI

## Frontend Design Philosophy

**Aesthetic direction: Analytics Showcase / Learning Tool**

This is a portfolio project that demonstrates data science and engineering skill — not a commercial product for sale.
It should feel like high-quality editorial data journalism (FiveThirtyEight, The Pudding, NYT data desk) with a UFC subject matter.

**Core visual principles:**
- **Purpose over polish**: Content and data legibility come first. Every design decision should make the data easier to read and understand, not impress with visual effects
- **Mobile-first**: All layouts must be fully usable on a phone screen. Design at 375px, enhance upward
- **Background**: `#0f1117` dark base (dark mode) / `#ffffff` clean white (light mode) — both equally polished
- **Accent**: `#e63946` UFC red — used for active state indicators, key stats, primary actions only. Not decorative
- **Typography**: IBM Plex Sans and IBM Plex Mono, self-hosted via `@fontsource` (imported in `main.tsx`).
  Titles and labels use the named styles in `index.css`: `type-page-title`, `type-section-title`, `type-label`, `type-badge`.
  Body text uses `text-xs`/`text-sm`/`text-md`/`text-base`; no arbitrary `text-[Npx]` sizes.
  Numbers use `font-mono tabular-nums`.
- **Data visualization**: Data-ink ratio over decoration. No chart junk. Color used to encode meaning only, not to fill space. Animation should communicate change, not entertain
- **Avoid**: Dramatic shadows for their own sake, glassmorphism, gradient meshes, premium-product marketing patterns (hero sections with taglines, "Get started" CTAs, pricing-table layouts)
- **Look like**: A well-crafted data analysis that someone built because they love MMA and data — approachable, credible, technically impressive

**Design token source of truth:** `frontend/src/index.css` `@theme` block
All colors, shadows, and fonts are defined as CSS custom properties — never hardcode values in components.

## Frontend Architecture & Scalability

**Routing approach: page-based navigation**

Each feature is a separate route with its own lazy-loaded JS chunk.
This is the right pattern for a data analytics platform — each tool is a complete independent experience, not a scroll section.

**Adding new features:** two steps, no architectural changes needed:
1. Create `frontend/src/pages/YourNewPage.tsx`
2. Add the route to `frontend/src/router/index.tsx`

**Sub-tabs within a page:** use a tab component rendered inside the page, keeping the parent route stable and tab state in URL params (`?tab=style-evolution`).
Do not nest routes unless the sub-pages are truly independent experiences.

**Component organization:**
- `components/common/` — reusable primitives (Button, Card, Badge, Modal)
- `components/layout/` — page shell (Header, Layout, ThemeProvider)
- `components/features/` — feature-specific components (FighterCard, FightCard, PredictionSlider, etc.)
- Each feature page imports from `components/features/` — not from other pages

**State philosophy:** Local state first (useState), Context for truly cross-cutting state (theme, auth if added).
Avoid global stores for page-specific data — use fetch-on-mount with loading/error states per page.

**Mobile patterns:**
- Header: logo + toggle visible always; hamburger on < md; full nav on md+
- Pages: single-column on mobile, 2-col on sm, multi-col on lg
- Touch targets: minimum 44×44px for all interactive elements
- No horizontal scroll at any breakpoint

## Documentation Guidelines
- All .md files should be placed in the `docs/` directory
- Keep documentation organized and up-to-date with code changes
- **Auto-update README.md**: Update README.md whenever significant project changes occur
- **Auto-update requirements.txt**: Add new dependencies immediately when introduced

# important-instruction-reminders
Do what has been asked; nothing more, nothing less.
NEVER create files unless they're absolutely necessary for achieving your goal.
ALWAYS prefer editing an existing file to creating a new one.
NEVER proactively create documentation files (*.md) or README files. Only create documentation files if explicitly requested by the User.
When creating .md files, place them in the docs/ directory.

## Task Master AI Instructions
**Import Task Master's development workflow commands and guidelines, treat as if import is in the main CLAUDE.md file.**
@./.taskmaster/CLAUDE.md
