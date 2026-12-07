# Private live preview: the site on this machine, reading the production live
# tables, with live results on, while they stay off on the real site.
#
# Two terminals, from the repository root:
#     .\scripts\live-preview.ps1 api    # terminal 1: the API on http://127.0.0.1:8000
#     .\scripts\live-preview.ps1 web    # terminal 2: the site on http://localhost:3100
# Stop each with Ctrl+C.
#
# The API logs in as live_preview (migration 021, LIVE_PREVIEW_DATABASE_URL in
# .env), which can read only the upcoming and live tables and cannot write
# anything; it refuses to start as any other login. Only the Upcoming page
# works: every other page needs tables this login cannot read.
# See docs/live-replay.md, "Private live preview on fight night".

param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('api', 'web')]
    [string]$Part
)

$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..')

function Test-PortFree([int]$Port) {
    $busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($busy) {
        $ids = ($busy | Select-Object -ExpandProperty OwningProcess -Unique) -join ', '
        Write-Host "Port $Port is already in use by process $ids. Stop it first (Stop-Process -Id <id>)." -ForegroundColor Red
        exit 1
    }
}

if ($Part -eq 'api') {
    Test-PortFree 8000
    $line = Get-Content (Join-Path $root '.env') | Where-Object { $_ -like 'LIVE_PREVIEW_DATABASE_URL=*' } | Select-Object -First 1
    if (-not $line) {
        Write-Host "LIVE_PREVIEW_DATABASE_URL is not in $root\.env" -ForegroundColor Red
        exit 1
    }
    $url = $line.Substring('LIVE_PREVIEW_DATABASE_URL='.Length).Trim().Trim('"').Trim("'")

    # This shell only; nothing here changes .env or anything in production.
    $env:DATABASE_URL = $url               # every engine in the API, as live_preview
    $env:CHAT_DATABASE_URL = $url
    $env:LIVE_PREVIEW_DATABASE_URL = $url
    $env:LIVE_PUBLIC = 'true'              # live results on, in this local API only
    # The tests' switch: one connection per engine, no overflow, instead of
    # 10 plus 20. The Upcoming and live pages use only the read engine, so the
    # preview holds one connection; the role itself allows three.
    $env:DB_MINIMAL_POOL = '1'
    $env:SKIP_CACHE_WARMUP = '1'           # the warm-up reads tables this login cannot
    # Real feeds, real clock, public schema: clear anything a replay left in this shell.
    foreach ($v in 'LIVE_CLOCK_URL', 'LIVE_UFC_FEED_URL', 'LIVE_ESPN_SCOREBOARD_URL', 'LIVE_DB_SCHEMA', 'LIVE_CACHE_SECONDS') {
        Remove-Item "Env:$v" -ErrorAction SilentlyContinue
    }

    Push-Location (Join-Path $root 'backend')
    try {
        python -m live.health --check-login
        if ($LASTEXITCODE -ne 0) { exit 1 }
        Write-Host "Live preview API on http://127.0.0.1:8000. Ctrl+C stops it." -ForegroundColor Green
        python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
    } finally {
        Pop-Location
    }
} else {
    # 3100, not Vite's usual 3000, so it runs beside a normal dev server.
    Test-PortFree 3100
    Remove-Item Env:VITE_LIVE_POLL_MS -ErrorAction SilentlyContinue   # the site's own 30 s refresh
    Push-Location (Join-Path $root 'frontend')
    try {
        Write-Host "Live preview site on http://localhost:3100/upcoming. Ctrl+C stops it." -ForegroundColor Green
        # Vite directly: PowerShell swallows the `--` that `npm run dev -- --port` needs.
        npx vite --port 3100 --strictPort
    } finally {
        Pop-Location
    }
}
