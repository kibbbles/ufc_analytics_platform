# Kabe's Maybes - UFC Analytics Platform

ML-powered UFC fight analytics.
It scrapes every UFC event from UFCStats.com, trains models on historical outcomes, publishes predictions for upcoming cards, and keeps a public scorecard of every live prediction against the Vegas favorite.

**Live site:** [kabes-maybes.vercel.app](https://kabes-maybes.vercel.app)

## What's on the site

- **Upcoming Card** - win probability and method breakdown for every announced bout, with the Vegas line beside the model's split.
  Predictions refresh after the Sunday retrain and again on Friday and Saturday, then freeze once a fight's card section starts.
- **Live results** - on fight night the card shows each bout's status and round as it happens, from UFC.com's live feed, cross-checked against ESPN.
  Results stay hidden until the viewer chooses to reveal them.
- **Model Scorecard** - every frozen pre-fight prediction with its result, per-event accuracy, the Vegas line and favorite for each fight, and a fight search.
- **Betting Insights** - a strategy builder over every live pick with a pre-fight Vegas line.
  Stack traits of the fighter to back (Vegas pick, younger, taller, fresher and more), narrow by odds, style matchup or situation (layoff, KO loss, weight move, debut, main event), and watch a $1,000 bankroll against always betting the favorite, inside a 90% confidence interval.
  It also ranks strategies, shows the calibration of the model and the odds, and lists every bet a strategy would have made and every underdog who won.
- **Fighter Lookup** - any fighter's record, physical stats and fight history.
- **Fight Database** - every UFC event and fight card since 1993.
- **Style Evolution** - how finish rates, output and physical stats have changed by year and weight class since 2015.
- **Fighter Endurance** - round-by-round performance profiles for individual fighters.
- **UFC Stats Assistant** - a chat widget on every page that answers natural-language questions with live SQL against the database (for example "What is Khabib's UFC record?").

## Model performance

The model has not beaten simply picking the Vegas favorite, and the site says so.

| Measure | Model | Comparison | Fights |
|---|---|---|---|
| Held-out test set (win/loss) | 61.7% accuracy, ROC AUC 0.66 | Coin flip: 50%, AUC 0.50 | 990 |
| Live pre-fight predictions | 58.1% (205 correct) | - | 353 |
| Live predictions with a Vegas line | 57.6% (186 correct) | Vegas favorite: 64.7% (209 correct) | 323 |
| Fights where the model and Vegas disagreed | Model right 30 times | Vegas right 53 times (exact McNemar p = 0.015); neither 2 (draws) | 85 |

Live numbers are as of Dec 14, 2026; the Model Scorecard on the site always shows the current ones.
A draw or no contest counts as a wrong pick for both the model and the Vegas favorite, since each picked a winner.
The win/loss classifier is re-selected on every retrain by validation AUC from logistic regression, random forest and gradient boosting (XGBoost).
The method classifier (KO/TKO, submission, decision) is a random forest.
Live predictions are frozen before each fight's section starts, so the scorecard never shows a number recomputed after the result was known.

## Tech stack

### Backend
- **Framework:** FastAPI 0.115.5, Uvicorn (dev), Gunicorn with UvicornWorker (prod)
- **Database:** PostgreSQL on Supabase, through SQLAlchemy 2.0 with raw SQL (`text()`), no ORM model layer
- **ML:** scikit-learn, XGBoost, pandas, numpy
- **Hosting:** Google Cloud Run (`kabes-maybes-api`, `us-central1`)

### Frontend
- **Framework:** React 19 with TypeScript 5.9 (Vite)
- **Styling:** Tailwind CSS v4 (CSS-first, `@theme` block in `index.css`); color meanings are in `docs/color-scheme.md`
- **Charts:** Recharts and D3
- **Routing:** React Router v6, every page lazy-loaded
- **Hosting:** Vercel, deployed on every push to `main`

### Data
- **Source:** UFCStats.com - 802 events (Nov 1993 to Dec 2026), 4,528 fighters, 9,050 fights and 42,092 per-round stat rows as of Dec 13, 2026
- **Odds:** The Odds API, captured before each fight's section starts
- **Live results:** UFC.com's live fight feed, cross-checked against ESPN's scoreboard
- **ETL:** four phases - foreign-key resolution, quality cleanup, type parsing, derived columns - followed by a validation gate

## API

Every endpoint is under `/api/v1`, with Swagger docs at `/docs`.

| Method | Path | Description |
|---|---|---|
| GET | `/health`, `/health/db`, `/health/ready` | Liveness, database readiness, startup check |
| GET | `/api/v1/fighters` | Paginated fighter list (`?search=`, `?page=`, `?page_size=`) |
| GET | `/api/v1/fighters/{id}` | Fighter profile, physical stats and career record |
| GET | `/api/v1/fights` | Paginated fight list (event, fighter, weight class, method) |
| GET | `/api/v1/fights/search` | Search all fights, with prediction data where it exists |
| GET | `/api/v1/fights/{id}` | Fight detail with round-by-round stats |
| GET | `/api/v1/events` | Paginated event list (`?year=`) |
| GET | `/api/v1/events/{id}` | Event detail with its fight card |
| GET | `/api/v1/upcoming/events` | Upcoming events by date |
| GET | `/api/v1/upcoming/events/{id}` | Upcoming card with predictions, odds and traits |
| GET | `/api/v1/upcoming/bouts` | Every predicted upcoming bout, for the odds calculator |
| GET | `/api/v1/upcoming/fights/{id}` | One upcoming fight with its feature differentials |
| GET | `/api/v1/upcoming/fights/{id}/breakdown` | Style percentiles and the model's reasons for the pick |
| GET | `/api/v1/live/events/{id}` | Fight-night state of a card: sections, statuses, provisional results |
| GET | `/api/v1/past-predictions` | Scorecard summary and recent outcomes |
| GET | `/api/v1/past-predictions/stats` | Accuracy by conviction bucket and weight class |
| GET | `/api/v1/past-predictions/events` | Past events with per-event accuracy |
| GET | `/api/v1/past-predictions/events/{id}` | Every prediction for one past event, with the Vegas line |
| GET | `/api/v1/past-predictions/fights` | Search across past predictions |
| GET | `/api/v1/past-predictions/fights/{id}` | One past prediction |
| GET | `/api/v1/past-predictions/fights/{id}/breakdown` | Style as of the bout date and the stored reasons of the model that made the pick |
| GET | `/api/v1/analytics/style-evolution` | Finish rates, output and physical stats by year (`?weight_class=`) |
| GET | `/api/v1/analytics/fighter-endurance/{id}` | Round-by-round performance profile |
| GET | `/api/v1/analytics/betting-insights/picks` | Every settled live pick with pre-fight odds; the Betting Insights page builds its strategies from it |
| POST | `/api/v1/chat` | Natural-language question to SQL to answer (Groq, gpt-oss-120b) |

## Automation

Nine GitHub Actions workflows and three Cloud Scheduler jobs keep the site current.

```
Daily    02:37 UTC  daily-keepalive        keep the Supabase project awake
Daily    06:23 UTC  pipeline-health        open an issue if a pipeline run failed, a finished card
                                           was not archived, or a fight is counted twice

Friday   17:47 UTC  upcoming-predictions   scrape announced cards, section start times and odds,
                                           then compute predictions (GitHub cron)
Saturday 14:41 UTC  upcoming-predictions   the same job, started by Cloud Scheduler; fights whose
                                           section has started stay frozen

Every minute        kabes-maybes-live-poll Cloud Scheduler: while a card's live window is open, poll
                                           UFC.com and ESPN for statuses and results, every 10 seconds
                                           once the first bout starts; otherwise one query and done

Sunday   13:43 UTC  weekly-ufc-scraper     scrape completed events (started by Cloud Scheduler)
                 -> post-scrape-clean      ETL, validation, and the pre-fight prediction archive
                 -> feature-engineering    rebuild training_data.parquet
                 -> retrain                retrain, commit the models, recompute upcoming predictions
                 -> deploy-backend         build and deploy the API to Cloud Run

Push or PR          pipeline-check         run the pipeline's gates and test suites against live data
```

Each Sunday step starts only when the one before it succeeded.
Saturday and Sunday are started by Cloud Scheduler through GitHub's workflow dispatch API, because GitHub's own cron ran them hours late.
`scripts/check-pipeline.sh` is the same check as `pipeline-check`, runnable locally and wired into a pre-push hook (`git config core.hooksPath .githooks`).

## Local development

### Prerequisites
- Python 3.12+
- Node.js 18+
- A PostgreSQL database or Supabase project

### Backend

```bash
git clone https://github.com/kibbbles/ufc_analytics_platform.git
cd ufc_analytics_platform

python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r backend/requirements.txt
```

Create `.env` in the project root (see `.env.example`):
```
DATABASE_URL=postgresql://...
ENVIRONMENT=development
LOG_LEVEL=DEBUG
ALLOWED_ORIGINS=["http://localhost:3000"]
```

```bash
cd backend && python run_dev.py
# API:  http://localhost:8000
# Docs: http://localhost:8000/docs
```

### Frontend

```bash
cd frontend && npm install
npm run dev         # http://localhost:3000, proxies /api to :8000
npm run build       # production build
npm run type-check
npm run lint
npm test
```

## Project structure

```
ufc_analytics_platform/
├── backend/
│   ├── api/                  # FastAPI app, health routes, v1 endpoints
│   ├── analytics/            # betting picks and bout traits for Betting Insights
│   ├── core/                 # settings, logging, middleware
│   ├── db/                   # engine, session, schema.sql, migrations/
│   ├── features/             # feature engineering -> training_data.parquet
│   ├── live/                 # fight-night poller, sources, and the replay harness
│   ├── ml/                   # training, prediction, explanations
│   ├── models/               # trained model artefacts and metrics.json
│   ├── schemas/              # Pydantic v2 response models
│   ├── scraper/              # UFCStats scrapers, ETL phases, archive, health checks
│   ├── scripts/              # one-off backfills, benchmarks, chat evaluation
│   └── tests/                # API and pipeline tests against the live database
├── frontend/src/
│   ├── components/           # common/, layout/, features/
│   ├── hooks/  pages/  router/  services/  store/  types/  utils/
├── scripts/                  # check-pipeline.sh, live preview and health scripts
├── docs/                     # live replay, color scheme, project history and writeup
├── .github/workflows/        # the nine workflows above
└── Dockerfile                # Python 3.12-slim, Gunicorn
```

## Author

**Kabe** (kay-bee) - [@kibbbles](https://github.com/kibbbles)

---

**Last updated:** 2026-12-13
