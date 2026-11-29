# Live results: what to do after December 5

The Phase 0 recorder captures UFC Fight Night: Adesanya vs. Magomedov on 2026-12-05.
Phase 1 (branch `live-results-phase1`) is built against a rebuilt Nov 21 event, and every in-progress value in it is a guess until that recording exists.
These steps turn the recording into facts, replace the guesses, and ship Phase 1.
Do them in order: each step depends on the one before it.

## 1. Confirm the recording, then stop the trigger

The Cloud Scheduler job fires at 14:25 UTC and its cron repeats yearly, so it must be deleted once the run is confirmed.

```bash
gcloud run jobs executions list --job kabes-maybes-recorder --region us-central1 --limit 3
gcloud scheduler jobs list --location us-central1
```

The Dec 5 execution must show as succeeded (exit 0).
Then check the rows landed for both sources:

```sql
SELECT source, COUNT(*) AS polls, COUNT(*) FILTER (WHERE changed) AS bodies,
       COUNT(*) FILTER (WHERE error IS NOT NULL) AS errors,
       MIN(fetched_at), MAX(fetched_at)
FROM live_feed_snapshots
WHERE recording = 'ufc-1352'
GROUP BY source;
```

Expect roughly one poll a minute per source from about 14:25 UTC until every bout is final, plus the 20-minute grace period.
A gap of more than a few minutes, or a run of errors, means part of the night is missing and the analysis in step 3 must say so.

Only after both checks pass:

```bash
gcloud scheduler jobs delete kabes-maybes-recorder-dec05 --location us-central1
```

Leave the `api:recorder-20261205` image tag alone until the analysis is done.

## 2. Build the replay fixture

Write the decompressed bytes straight to the file with `gzip.decompress(body_gz)`.
Never pipe a body through `python -c ... sys.stdin`: stdin is cp1252 on this Windows machine, which is how the Nov 21 ESPN fixture got garbled.

Save the final UFC.com and ESPN documents next to the Nov 21 ones in `backend/live/replay/fixtures/`, plus the full sequence of changed bodies for the in-progress analysis.
Then run the mojibake check:

```bash
cd backend && pytest live/tests/test_decoding.py -v
```

Report the card's accented names and confirm each one reads correctly.

## 3. Analyse the recording

Answer these from the recording, with counts, before changing any code:

- **Status values.** Every bout-level and event-level status UFC.com used while a fight was on, and every ESPN status. These replace the PROVISIONAL values.
- **Result latency.** For each bout, the time between the UFC tracker's own `results` timestamp and the first poll where UFC.com showed the result. Do the same for ESPN against `unofficial_winner_*`. Give the median and the worst case.
- **ESPN vs UFC.com lag.** How long after UFC.com did ESPN post each result. This sets `LIVE_ESPN_WAIT_SECONDS` (currently 180 in `backend/core/config.py`): pick a value that covers the observed worst case with some margin, and state the margin.
- **Card changes.** On 2026-11-23 UFC.com listed 12 bouts and ESPN listed 13. Say what each source showed on the night, and how any cancellation or late change appeared.
- **Anything else unexpected.** For example corrections, a result that changed after it was posted, or play-by-play details appearing before a bout was final.

## 4. Replace the provisional values

Update the values marked PROVISIONAL:

- `backend/live/sources.py`: UFC.com status map and `ESPN_CANCELLED`.
- `backend/live/replay/rebuild.py`: `UFC_LIVE_STATUS`, `UFC_EVENT_LIVE_STATUS`, `ESPN_IN_PROGRESS`, and the publishing-lag and empty-details assumptions in the module docstring.
- `LIVE_ESPN_WAIT_SECONDS` from step 3.

Report every difference between what the recording showed and what Phase 1 assumed, including the ones that needed no code change.

## 5. Re-run the replays

```bash
cd backend && pytest live/tests -v
```

Then replay the Dec 5 card and each scenario locally by following `docs/live-replay.md`.
Kabe checks the phone layout himself from that runbook before anything ships.

## 6. Open the pull request

```bash
git fetch origin
git switch live-results-phase1
git rebase origin/main
bash scripts/check-pipeline.sh
git push -u origin live-results-phase1
```

Rebase before pushing: a push from an out-of-date branch once leaked a hook test onto main.
Open the PR against `main`. Merging is Kabe's call.

## 7. After the merge

1. Apply migration `013_live_results.sql` on Supabase.
2. Deploy the poller as a private Cloud Run service, with a Cloud Scheduler job that calls it every minute.
3. The frontend ships through Vercel on the merge itself.
4. On the next card, watch the first live night end to end and compare what the site showed against UFC.com.

Once Phase 1 is live and one real event has run through it, the recorder job and its `api:recorder-20261205` image can be retired.
