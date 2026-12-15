# Replaying a fight night locally

The live-results work on branch `live-results-phase1` can be run end to end on one machine, without waiting for a real event.
A replay rebuilds UFC Fight Night: Prochazka vs. Stirling (Nov 21, 2026) minute by minute, serves it from a fake UFC.com and ESPN, and lets the real poller, API and page react to it.
A full card replays in about 10 minutes.

Nothing here touches production.
The replay uses its own PostgreSQL container, and the seed script refuses any database that is not on this machine.

## What is real and what is assumed

The replay is built from the real final UFC.com and ESPN documents for Nov 21 and from the timestamps UFC.com records for each bout (fight open, round starts, fight over, result posted).
The pre-fight shapes come from the real Dec 5, 2026 feeds before that event.

The in-progress shapes are **provisional**.
No live document has been seen yet, so the status values used while a fight is on (`Live` on UFC.com, `STATUS_IN_PROGRESS` on ESPN), ESPN's cancelled status, and the assumption that results publish with no lag are all invented.
Each one is marked `PROVISIONAL` in `backend/live/replay/rebuild.py` and `backend/live/sources.py`.
The 3 minutes a result waits for ESPN (`LIVE_ESPN_WAIT_SECONDS`, default 180) is provisional too.
The Dec 5 recording does not replace them here: it is replayed as recorded instead, by `backend/live/replay/recording.py` and `backend/live/tests/test_dec05_recording.py`.
Dec 5 showed the bout statuses Upcoming, Live, Over and Final, with the result usually appearing during Live.

## What runs, and why

A replay needs five things, and nothing else:

| # | Process | Why |
|---|---|---|
| 1 | PostgreSQL in Docker | Holds the replay card and the live tables, apart from production |
| 2 | API (`run_dev.py`) | Serves the card and `/live` to the page |
| 3 | Frontend (`npm run dev`) | The page you watch |
| 4 | Replay server | The fake UFC.com and ESPN, and the replay clock |
| 5 | Poller | Reads the fake feeds once a replay minute and writes the live tables |

Each of 2 to 5 gets its own terminal.
Use a normal browser to watch; nothing else is needed.

## One-time setup

From the repository root:

```bash
git checkout live-results-phase1
pip install -r backend/requirements.txt
cd frontend && npm install
```

## Run a replay

Do the steps in this order.
The replay clock starts the moment the replay server starts (step 7), so everything else is ready before it.

### 1. Start Docker Desktop

Docker on this machine is Docker Desktop (4.43) on WSL 2.
Its engine runs inside a WSL distro named `docker-desktop`, which Docker Desktop starts and stops itself.
There is no separate engine or service to manage.

Start it from your own PowerShell or Git Bash window, or from the Start menu entry "Docker Desktop":

```bash
docker desktop start
```

It returns once the engine is running.
The whale icon appears in the system tray; the Docker Desktop window may stay closed, and nothing here needs it.

Check it is ready:

```bash
docker desktop status
docker info --format "{{.ServerVersion}}"
```

`status` reports the engine as `running`, and `docker info` prints a version number.

Start it only from a terminal or the Start menu that you are using yourself.
Started from a background process, such as an agent's shell, it runs with no tray icon and no window you can reach, and the Start menu entry then does nothing because one copy is already running.
If that has happened, `docker desktop stop` from your own terminal stops it.

### 2. Start the replay database (terminal 1, repository root)

```bash
docker compose -f backend/live/replay/docker-compose.yml up -d --wait
```

It returns when the database is healthy.
Its data lives in memory and is discarded when it stops.

### 3. Load the card (terminal 1)

```bash
cd backend
python -m live.replay.seed
```

It prints `Seeded UFC Fight Night: Prochazka vs. Stirling as today's card (...)`.
The card is moved to today's UTC date with the same times of day, so it shows as today's event.
If UTC midnight passes before you start the replay, run this step again.

### 4. Start the API (terminal 2)

The API and the poller both need the replay settings, which point them at the replay database, the fake feeds and the replay clock.

PowerShell:

```powershell
cd backend
$env:DATABASE_URL = "postgresql://postgres:replay@127.0.0.1:54329/kabes_replay"
$env:LIVE_UFC_FEED_URL = "http://127.0.0.1:8765/api/v3/event/live/{fmid}.json"
$env:LIVE_ESPN_SCOREBOARD_URL = "http://127.0.0.1:8765/apis/site/v2/sports/mma/ufc/scoreboard?dates={date}"
$env:LIVE_CLOCK_URL = "http://127.0.0.1:8765/replay/clock"
$env:LIVE_CACHE_SECONDS = "1"
python run_dev.py
```

Git Bash:

```bash
cd backend
export DATABASE_URL=postgresql://postgres:replay@127.0.0.1:54329/kabes_replay
export LIVE_UFC_FEED_URL='http://127.0.0.1:8765/api/v3/event/live/{fmid}.json'
export LIVE_ESPN_SCOREBOARD_URL='http://127.0.0.1:8765/apis/site/v2/sports/mma/ufc/scoreboard?dates={date}'
export LIVE_CLOCK_URL=http://127.0.0.1:8765/replay/clock
export LIVE_CACHE_SECONDS=1
python run_dev.py
```

Leave it running.
Until step 7, its log shows errors for `/live` because the replay clock is not up yet; that is expected.

### 5. Start the frontend (terminal 3)

The real site refreshes the live card every 10 seconds while the card is live, and every 30 seconds otherwise.
At replay speed that would skip minutes of the event between refreshes, so the replay refreshes every 2 seconds.

PowerShell:

```powershell
cd frontend
$env:VITE_LIVE_POLL_MS = "2000"
npm run dev
```

Git Bash:

```bash
cd frontend
VITE_LIVE_POLL_MS=2000 npm run dev
```

### 6. Open the page

Open `http://localhost:3000/upcoming` and expand UFC Fight Night: Prochazka vs. Stirling.
It shows the ordinary card for now, with no live bar.

To check the phone layout, open the browser's developer tools (F12), turn on the device toolbar (Ctrl+Shift+M), and pick a phone around 390 pixels wide.

### 7. Start the replay server (terminal 4)

```bash
cd backend
python -m live.replay.server --minutes 10
```

The replay clock starts now, at 14:45 UTC on the event's clock, 15 minutes before the prelims.
See [Scenarios](#scenarios) for the options that replay a particular situation.

### 8. Start the poller (terminal 5), straight after step 7

Open terminal 5 and run the step 4 block for your shell, but replace its last line (`python run_dev.py`) with:

```bash
python -m live.poller --loop
```

It prints every poll: what it checked, what changed, and any warning or error.
It stops by itself once the replay has finished.

### 9. Watch

The live bar appears on the card within a few seconds.

- The bar reads "Starts" and the first section's start in your time zone, then "Live" once a bout is under way, then "Card finished".
- Under it, a strip names the bout in progress and its round ("Now"), or between bouts the next to start ("Up next"). Tapping it scrolls to that bout and outlines it for a moment. It disappears once nothing is left to fight.
- Section headers show each section's start in your local time, then "Under way" and "Finished".
- Each bout moves from Upcoming to "In progress · R1", R2 and so on, to Final.
- Results stay hidden until you press "Show result", "Reveal prelims" or "Reveal all results".
  Your choices are kept in this browser for this replay only.
- A revealed result shows the winner, method and round, and whether the model's pick won.
- A result UFC.com changed after it was shown says so under it, with what changed: "Corrected by UFC.com at 12:54 PM: was split decision, now unanimous decision".
- Below 1280 pixels wide, the floating chat and calculator buttons step aside while the live card is on screen, so they never cover its buttons. They come back when you scroll away from the card, and stay while their own panel is open.
- Under it, "Cross-checked with ESPN" when ESPN posted the same result, or "Not cross-checked: UFC.com only" in amber when ESPN had not posted it within the ESPN wait.
- A result UFC.com has posted but ESPN has not yet reads "Result pending" with "Waiting for ESPN to confirm." under it for up to the ESPN wait.
  In the rebuild ESPN posts a few seconds after UFC.com, so Topuria vs. Luna waits one poll at 18:01 in every scenario.

## Scenarios

Each scenario is the Nov 21 card with one situation edited in.
`--start-at` starts the clock at an event time (UTC) just before that situation, and a longer `--minutes` slows the replay so it lasts long enough to watch.
The page shows times in your local time zone; `--start-at` and the table use UTC.

| Scenario | Command for step 7 | When (UTC) | What the page must do |
|---|---|---|---|
| `base` | `--minutes 10` | whole card | Every real result, in order, nothing early |
| `late_replacement` | `--scenario late_replacement --minutes 10` | from the start | Matthews vs. Abdullayev reads "Off the card"; Matthews vs. Fakhretdinov appears with no prediction |
| `cancelled` | `--scenario cancelled --minutes 10` | 15:45 | Gaziev vs. Teixeira turns Cancelled, with no result |
| `no_contest` | `--scenario no_contest --minutes 10 --start-at 16:45` | 17:04 | Albazi vs. Costa reveals as a no-contest, never a winner |
| `sources_disagree` | `--scenario sources_disagree --minutes 30 --start-at 18:30` | 18:38 to 18:45 | Cannonier vs. Aliskerov reads "Result pending"; once the sources have disagreed for 5 minutes (from about 18:44) the poller logs an error each poll; Aliskerov's win shows after ESPN corrects |
| `feed_outage` | `--scenario feed_outage --minutes 30 --start-at 18:55` | 19:02 to 19:13 | Each poll logs the failure; after 3 event minutes without UFC.com the card shows "Live updates paused" and unfinished bouts read "Result pending"; Horiguchi's result appears once the feed is back |
| `draw` | `--scenario draw --minutes 10 --start-at 19:20` | 19:40 | Hooker vs. Ortega reveals as a draw, never a winner |
| `espn_malformed` | `--scenario espn_malformed --minutes 30 --start-at 17:52` | 17:55 to 18:08 | ESPN answers in a shape the poller cannot read; each poll from 17:55 to 18:07 logs "ESPN reply unreadable" as an error, and statuses keep updating; Topuria vs. Luna reads "Result pending" and "Waiting for ESPN to confirm." from 18:01, reveals as "Not cross-checked" from 18:04, and "Cross-checked with ESPN" from 18:08 |

`python -m live.replay.server --list` describes every scenario.

### Running the next scenario

The API (terminal 2) and the frontend (terminal 3) keep running between scenarios.

1. Stop the poller (terminal 5) and the replay server (terminal 4) with Ctrl+C.
2. In terminal 1, load a fresh card: `python -m live.replay.seed`.
   This clears the previous replay's results, and gives the card a new id so your earlier reveals do not carry over.
3. Reload the page and expand the card.
4. Start the replay server with the scenario's command (step 7), then the poller (step 8).

## Replaying the Dec 5 recording

The Dec 5 2026 card (UFC Fight Night: Adesanya vs. Kopylov) can be replayed as recorded instead of the Nov 21 rebuild.
Its feeds are the real UFC.com and ESPN replies from that night, moved to today's date so the site lists the card and the poller polls it.
The card carries the pre-fight predictions and odds the site showed that week, so a revealed result says whether the model's pick won.

Dec 5 had no corrected result.
`--inject-correction` adds one: Hussein vs. Sosa's unanimous decision, posted at 17:46 UTC, reads as a split decision until 17:54, then as recorded.
ESPN cross-checks only the winner, so nothing is held and the page shows "Corrected by UFC.com at ..." under the result.

Do steps 1 to 6 above, with these changes:

- Step 3: `python -m live.replay.seed --recording dec05`
- Step 4: also set `LIVE_PUBLIC=true`, since live results are off by default and the API answers 404 without it.
- Step 7: `python -m live.replay.server --recording dec05 --today --inject-correction --minutes 40`

The night runs from 14:30 to 22:44 UTC, so `--minutes 40` replays it at about 12x: one event minute every 5 seconds, and a result about every 3 minutes.
The first bout starts about 2 minutes in, and the corrected result arrives about 16 minutes in.

## Private live preview on fight night

While live results are off on the site (`LIVE_PUBLIC` off in production), you can watch a real card come in through the real live card on this machine.
The local API reads the production upcoming and live tables as `live_preview` (migration 021), a login that can read those six tables and cannot write anything.
It refuses to start as any other login.
Only the Upcoming page works; every other page needs tables this login cannot read.
Nothing in production changes: not the poller, its Scheduler job, or the site.

The login's connection string is `LIVE_PREVIEW_DATABASE_URL` in the repository's `.env`.

Start it from the repository root, in two PowerShell windows:

```powershell
.\scripts\live-preview.ps1 api    # window 1: the API on http://127.0.0.1:8000
.\scripts\live-preview.ps1 web    # window 2: the site on http://localhost:3100
```

Open `http://localhost:3100/upcoming` and expand the event.
The site uses port 3100 so it can run beside a normal dev server on 3000.
The API still needs port 8000, so stop any other local API first; the script refuses to start if 8000 is taken.
The live bar appears from the day before the event (UTC), and the card refreshes every 30 seconds, or 10 while the card is live, as on the real site.

The API holds one database connection.
The script sets `DB_MINIMAL_POOL=1`, the switch the tests use, so each engine keeps one connection with no overflow, and the Upcoming and live pages use only one engine.
On fight night the database is also serving the shadow poller, the recorder, the Saturday prediction run and the public API.

Stop it with Ctrl+C in each window.
If port 8000 or 3100 is still in use afterwards, the script says which process holds it; stop that process with `Stop-Process -Id <id>`.

### Fight-night health check

```powershell
.\scripts\live-health.ps1              # winners hidden
.\scripts\live-health.ps1 --spoilers   # also who won and how
```

It reads the database as `live_preview` and Google Cloud through `gcloud`, and changes nothing.
It shows the event's poll window, the poller's last request and its HTTP status, polls and errors in the last 15 minutes, each bout's status and whether its result is shown or held, and the recorder's trigger and last execution.
It ends with "No problems found." and exit code 0, or a list under "Problems" and exit code 1.

### Dress rehearsal

Run the preview and the health check any time from 00:00 UTC on the day before the event, when the live bar first appears.
Section start times come from UFC.com in the Friday and Saturday prediction runs, so before the Friday run the bar has no start time and the window is the fallback one (12:00 UTC the day before the event date to 12:00 UTC the day after).
If everything is right:

- The preview shows the live bar reading "Starts" with the first section's start in your time zone, and "results hidden".
  The bar gives the time only, with no day, so the day before it means the event day.
- It also shows an "Up next" strip naming the first bout, section headers with local start times, and every bout marked Upcoming.
- The health check shows the window not open yet, opening 15 minutes before the first section.
- The poller's last request is under a minute old, with 15 requests and HTTP 200 for all of them in the last 15 minutes.
  The poller is called every minute all week, but it writes nothing until the window opens.
- There are no polls and no bouts with a result yet.
- The recorder trigger reads "not found": fight nights are no longer recorded, and the check only expects a recording when a trigger exists for the event.
- The health check ends with "No problems found." and exit code 0.
- Its bout count matches the card on UFC.com.

For example, UFC 335 (Saturday Dec 12 2026) started its early prelims at 22:00 UTC (5:00 PM Eastern), so the bar read "Starts 5:00 PM EST" and the window opened at 21:45 UTC.

Don't press "Reveal all results" or "Show result" in the rehearsal.
The browser remembers that choice per event, so on fight night the preview would open with those results shown.
If you pressed one, press "Hide all results" before you close the page.

The card can still change after the rehearsal: the Friday prediction run (17:47 UTC) and the Saturday one (14:41 UTC, Cloud Scheduler `dispatch-upcoming-sat`) both refresh it.
On fight night, check the bout count against UFC.com again when you start the preview.

If the live bar is missing, check the API window for a `/live/events/<id>` request: a 404 there means the API was not started with this script.

### Starting late on fight night

The poller, the recorder and the prediction runs run in Google Cloud and GitHub, so none of them need this computer.
The preview only reads what the poller has already written, so starting it after the card has begun shows every bout so far, with each result hidden until you reveal it.
Start it with the same two commands, from the checkout whose `.env` holds `LIVE_PREVIEW_DATABASE_URL`.

## Automated checks

The same scenarios run in CI without a database or network:

```bash
cd backend && python -m pytest live/tests -q
```

To see the rebuilt documents themselves, write every minute to disk:

```bash
cd backend && python -m live.replay.rebuild ~/nov21-replay-snapshots
```

## Shut down

1. Stop the poller, the replay server, the frontend and the API with Ctrl+C in each terminal.
2. Stop the database, which discards its data:

   ```bash
   docker compose -f backend/live/replay/docker-compose.yml down
   ```

3. Stop Docker Desktop if you are not using it for anything else; it holds a few gigabytes of memory while it runs:

   ```bash
   docker desktop stop
   ```

   `docker desktop status` then reports it as stopped, and `wsl -l -v` shows `docker-desktop` as `Stopped`.
   The tray icon's "Quit Docker Desktop" does the same.

Do not run `wsl --shutdown` while Docker Desktop is running.
It stops the `docker-desktop` distro underneath it, and Docker Desktop reports "Unexpected WSL error".
Stop Docker Desktop first; after that, `wsl --shutdown` is safe if you want WSL's memory back.
