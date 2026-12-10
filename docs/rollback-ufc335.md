# Rollback: Betting Analytics before UFC 335

Three PRs merge to main on 2026-12-10 and 2026-12-11, in this order: live/ui-review, feat/upcoming-traits (#69), feat/betting-analytics-ui.
LIVE_PUBLIC stays off, so the live endpoints answer 404 and the site shows no live results.
This note returns the site to how it was before the first merge.

## What production ran before the first merge

| Piece | Before the merges |
|---|---|
| main | `80d0d4d` (Merge pull request #68, fix/bmf-not-title) |
| Vercel production | `dpl_AVsaadDFaBcwR24wbHjbSrDTKRao` (kabes-maybes-e90vnrbd8-kibbbles-projects.vercel.app) |
| Cloud Run API revision | `kabes-maybes-api-00305-g2t`, 100% of traffic |
| API image | `api@sha256:12c3d15f1e5048756ee34c0808b45b6e622b3eb5e349a60db71f5c9993ef63c2`, tagged `rollback-pre-dec12` |

The tag keeps the image through the repository's cleanup policy, which deletes untagged images beyond the 10 most recent versions.
Each build adds three versions, so without the tag the image would be gone after about three deploys.

## 1. Frontend: promote the previous Vercel deployment

The frontend is the fastest to roll back and covers anything the visitor sees.

1. Open https://vercel.com/kibbbles-projects/kabes-maybes/deployments.
2. Find `dpl_AVsaadDFaBcwR24wbHjbSrDTKRao` (commit `80d0d4d`, "Merge pull request #68").
3. Open its menu and choose **Instant Rollback**, then confirm.

With the Vercel CLI the same step is `vercel rollback kabes-maybes-e90vnrbd8-kibbbles-projects.vercel.app --scope kibbbles-projects`.
After an instant rollback, Vercel stops assigning new pushes to main to production.
Undo that once main is fixed, from the same page with **Undo Rollback**, or by promoting the fixed deployment.

## 2. API: send traffic back to the previous Cloud Run revision

```bash
gcloud run services update-traffic kabes-maybes-api \
  --region us-central1 --project kabes-maybes \
  --to-revisions kabes-maybes-api-00305-g2t=100
```

Check it with:

```bash
gcloud run services describe kabes-maybes-api --region us-central1 \
  --format="value(status.traffic)"
curl -s https://kabes-maybes-api-417674442311.us-central1.run.app/health
```

The next `deploy-backend` run (any push to main touching backend/, including Sunday's retrain) deploys a new revision and sends it all traffic, which undoes this step.
Revert the PRs (step 3) before that run, or pause it by disabling the Deploy Backend to Cloud Run workflow in GitHub Actions.
To return traffic to the newest revision later: `gcloud run services update-traffic kabes-maybes-api --region us-central1 --to-latest`.

## 3. Code: revert the merged PRs on GitHub

Revert in the reverse order of merging: feat/betting-analytics-ui first, then #69, then live/ui-review.

1. Open each merged PR on GitHub and press **Revert**.
   GitHub opens a revert PR.
2. Merge the revert PRs, newest first, waiting for the deploys between them.

From the command line, for each merge commit on main, newest first:

```bash
git checkout main && git pull
git revert -m 1 <merge commit sha>
git push origin main
```

Pushing a revert to main deploys the frontend and, where backend/ changed, the API.
With the pre-push hook enabled, the push first runs the pipeline check (about 2 minutes).
Once the reverts are deployed, undo the Vercel rollback and return Cloud Run to `--to-latest`, so the next push goes live as usual.

## What a rollback does not touch

- The shadow poller (`kabes-maybes-live-poller`) runs its own image, pinned by digest and tagged `live-shadow-20261206`.
  None of these merges or rollback steps changes it.
- The Dec 12 recorder job runs `api:recorder-20261205` and is unaffected.
- No database migration runs in these PRs.
  Migrations 013 and 020 were applied on 2026-12-06; the merges only add their SQL files.
- Betting Analytics remembers its on/off switch in each visitor's browser.
  After a frontend rollback the switch is simply gone.
