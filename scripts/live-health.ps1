# Fight-night health check of the live poller, read-only.
#
# Usage, from anywhere:
#     .\scripts\live-health.ps1                  # the open or next event
#     .\scripts\live-health.ps1 --spoilers       # also who won and how
#     .\scripts\live-health.ps1 --event PV7G94   # a given upcoming event
#
# Reads the database as live_preview (migration 021, LIVE_PREVIEW_DATABASE_URL
# in .env) and Google Cloud through gcloud. Exit code 0: no problems; 1:
# problems listed; 2: the check could not run. See backend/live/health.py.

$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..\backend')
try {
    python -m live.health @args
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
