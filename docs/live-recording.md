# Recording one fight night

`backend/scraper/record_live_feeds.py` records UFC.com's live feed and ESPN's scoreboard once a minute into `live_feed_snapshots` (migration 012).
Nothing on the site reads that table, and nothing from it goes into `fight_results`, `fight_stats` or any other fight table.
It runs as a one-off Cloud Run job, started by a one-off Cloud Scheduler trigger.

## Set up

1. Find the event's UFC.com feed id with `find_event_fmid` in `backend/scraper/ufc_live_feed.py`, or read `upcoming_events.ufc_event_fmid`.
   Do not reuse an id from an earlier event or a docstring.
2. Tag an image for the recording, for example `api:recorder-YYYYMMDD`, so the Artifact Registry cleanup policy keeps it.
3. Point the job at the event:

```bash
gcloud run jobs update kabes-maybes-recorder --region us-central1 --project kabes-maybes \
  --image us-central1-docker.pkg.dev/kabes-maybes/kabes-maybes/api:recorder-YYYYMMDD \
  --args=scraper/record_live_feeds.py,--ufc-fmid,FMID,--espn-date,YYYYMMDD,--start,YYYY-MM-DDTHH:MM:00Z,--max-hours,10,--only-year,YYYY
```

   `--start` is a few minutes before the first section.
   `--max-hours` covers the whole card plus the 20-minute grace period.
   `--only-year` makes the job exit at once in any other year, because a Scheduler cron repeats yearly.
   The job keeps `DATABASE_URL` from Secret Manager, 1 vCPU, 512 MiB, no retries and an 11-hour task timeout.
4. Create the trigger about five minutes before `--start`:

```bash
gcloud scheduler jobs create http kabes-maybes-recorder-MMMDD --location us-central1 --project kabes-maybes \
  --schedule "MM HH DD MM *" --time-zone UTC \
  --uri https://run.googleapis.com/v2/projects/kabes-maybes/locations/us-central1/jobs/kabes-maybes-recorder:run \
  --http-method POST --oauth-service-account-email SERVICE_ACCOUNT
```

If the card has already started, skip the trigger and run the job now with `--start` removed from its args (`gcloud run jobs execute kabes-maybes-recorder`).
Run only one recorder per event: a second copy writes a second row for every poll into the same recording.

## Check and remove

The job exits 0 once every bout is final in both sources for the grace period, and 1 if the recording is incomplete.
Read the exit status with `gcloud run jobs executions list --job kabes-maybes-recorder --region us-central1 --project kabes-maybes`.
The last log lines print a summary per source: rows saved, failed polls and changed bodies.

After the job exits, delete the trigger, because its cron fires again on the same date next year:

```bash
gcloud scheduler jobs delete kabes-maybes-recorder-MMMDD --location us-central1 --project kabes-maybes
```

The job itself and the image tag can stay; the job does nothing unless something runs it.

One event's recording takes about 5 MB in `live_feed_snapshots` (Dec 5 2026: 930 rows, 7 hours 48 minutes).
