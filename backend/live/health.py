"""live/health.py - fight-night health check of the live poller, read-only.

One screen for the night of an event: is the poller being called and
answering, are its polls clean, which bouts have results, and is the recorder
running. It reads the database as live_preview (migration 021), a login that
cannot write, and Google Cloud through gcloud as whoever is logged in there.

Results are hidden: each bout shows whether it has a result and whether ESPN
confirmed it, never who won. --spoilers shows winners and methods.

Exit code 0 when everything looks right, 1 when anything is listed under
"Problems", 2 when the check itself could not run.

Run from the repository root with scripts/live-health.ps1, or from backend/:
    python -m live.health                  # the next or current event
    python -m live.health --event PV7G94   # a given upcoming event
    python -m live.health --spoilers       # also who won and how
    python -m live.health --check-login    # only confirm the preview login (scripts/live-preview.ps1)

The login is LIVE_PREVIEW_DATABASE_URL, from the environment or the
repository's .env.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2
import psycopg2.extras

from live.poller import window_for

PROJECT = "kabes-maybes"
REGION = "us-central1"
POLLER_SERVICE = "kabes-maybes-live-poller"
POLL_JOB = "kabes-maybes-live-poll"
RECORDER_JOB = "kabes-maybes-recorder"
RECENT = timedelta(minutes=15)
STALE_AFTER = timedelta(minutes=3)   # Scheduler calls /poll every minute
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
ROLE = "live_preview"


class CheckFailed(RuntimeError):
    pass


# ── Database, as live_preview ──────────────────────────────────────────────────

def preview_url() -> str:
    url = os.environ.get("LIVE_PREVIEW_DATABASE_URL", "")
    if not url and ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if line.startswith("LIVE_PREVIEW_DATABASE_URL="):
                url = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not url:
        raise CheckFailed(f"LIVE_PREVIEW_DATABASE_URL is not set in the environment or {ENV_FILE}")
    return url


def connect():
    """A connection that is provably the read-only preview login, or an error."""
    try:
        conn = psycopg2.connect(preview_url(), connect_timeout=10)
    except psycopg2.Error as e:
        raise CheckFailed(f"cannot log in as {ROLE}: {str(e).strip().splitlines()[0]}") from e
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SELECT current_user, current_setting('default_transaction_read_only')")
        user, read_only = cur.fetchone()
    if user != ROLE or read_only != "on":
        conn.close()
        raise CheckFailed(f"logged in as {user} (read-only {read_only}), expected {ROLE} (read-only on); "
                          "LIVE_PREVIEW_DATABASE_URL must be the live_preview login")
    return conn


def rows(conn, sql: str, params: dict | None = None) -> list[dict]:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params or {})
        return [dict(r) for r in cur.fetchall()]


def pick_event(conn, event_id: str | None, now: datetime) -> dict:
    events = rows(conn, """
        SELECT ue.id, ue.event_name, ue.date_proper, ue.ufc_event_fmid,
               MIN(uf.section_start_at) AS first_section, COUNT(uf.id) AS bouts_on_card
        FROM upcoming_events ue
        LEFT JOIN upcoming_fights uf ON uf.event_id = ue.id AND (uf.archived IS NULL OR uf.archived = FALSE)
        GROUP BY ue.id
        ORDER BY ue.date_proper, ue.id
    """)
    for e in events:
        e["opens"], e["closes"] = window_for(e["date_proper"], e["first_section"])
    if event_id:
        match = [e for e in events if e["id"] == event_id]
        if not match:
            raise CheckFailed(f"no upcoming event {event_id}")
        return match[0]
    # The event whose window is open, else the next one to open.
    live = [e for e in events if e["opens"] <= now < e["closes"]]
    later = [e for e in events if e["opens"] > now]
    if live or later:
        return (live or later)[0]
    raise CheckFailed("no upcoming event with an open or future window")


# ── Google Cloud, through gcloud ───────────────────────────────────────────────

def gcloud(*args: str):
    exe = shutil.which("gcloud") or shutil.which("gcloud.cmd")
    if not exe:
        raise CheckFailed("gcloud is not on PATH")
    proc = subprocess.run([exe, *args, f"--project={PROJECT}", "--format=json"],
                          capture_output=True, text=True, encoding="utf-8", timeout=90)
    if proc.returncode != 0:
        msg = (proc.stderr.strip().splitlines() or ["no output"])[-1]
        raise CheckFailed(f"gcloud {' '.join(args[:3])} failed: {msg}")
    return json.loads(proc.stdout or "null")


def poll_requests(since: datetime) -> list[dict]:
    """Cloud Run's record of each /poll call: the only trace of a poll outside a window."""
    flt = (f'resource.type="cloud_run_revision" AND resource.labels.service_name="{POLLER_SERVICE}" '
           f'AND httpRequest.requestUrl:"/poll" AND timestamp>="{since.strftime("%Y-%m-%dT%H:%M:%SZ")}"')
    entries = gcloud("logging", "read", flt, "--limit=200", "--order=desc") or []
    return [{"at": _ts(e["timestamp"]), "status": e.get("httpRequest", {}).get("status")} for e in entries]


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


# ── Report ─────────────────────────────────────────────────────────────────────

def fmt(t: datetime | None, now: datetime | None = None) -> str:
    if t is None:
        return "never"
    local = t.astimezone().strftime("%I:%M %p").lstrip("0")
    s = f"{t.astimezone(timezone.utc):%Y-%m-%d %H:%M:%S} UTC ({local} local)"
    if now is not None:
        s += f", {ago(now - t)}"
    return s


def ago(d: timedelta) -> str:
    secs = int(d.total_seconds())
    future = secs < 0
    secs = abs(secs)
    d, rem = divmod(secs, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    text = (f"{d}d {h:02d}h {m:02d}m" if d else f"{h}h {m:02d}m" if h
            else f"{m}m {s:02d}s" if m else f"{s}s")
    return f"in {text}" if future else f"{text} ago"


def bout_line(b: dict, spoilers: bool) -> str:
    label = f"{b['fighter_a_name']} vs. {b['fighter_b_name']}"
    status = b["status"]
    if status == "in_progress" and b["live_round"]:
        status = f"in progress, {'after ' if b.get('between_rounds') else ''}R{b['live_round']}"
    detail = ""
    if b["status"] == "final":
        if b["hold_reason"]:
            detail = f"result held ({b['hold_reason']})"
        else:
            check = ("cross-checked with ESPN" if b["espn_agrees"] is True
                     else "ESPN disagrees" if b["espn_agrees"] is False else "not cross-checked")
            detail = f"result shown, {check}"
            if b["corrected_at"]:
                detail += f", corrected {fmt(b['corrected_at'])}"
        if spoilers and b["outcome"]:
            if b["outcome"] == "win":
                winner = b["fighter_a_name"] if b["winner_side"] == "a" else b["fighter_b_name"]
                detail += f": {winner} by {b['method'] or '?'}, R{b['end_round'] or '?'} {b['end_time'] or ''}".rstrip()
            else:
                detail += f": {b['outcome']}"
    order = f"{b['bout_order']:>2}" if b["bout_order"] else " ?"
    return f"  {order}  {label:<44} {status:<20} {detail}".rstrip()


def report(event_id: str | None, spoilers: bool) -> int:
    now = datetime.now(timezone.utc)
    problems: list[str] = []
    print(f"Fight-night health check, {fmt(now)}")

    conn = connect()
    try:
        ev = pick_event(conn, event_id, now)
        live_ev = (rows(conn, "SELECT * FROM live_events WHERE upcoming_event_id = %(e)s", {"e": ev["id"]}) or [None])[0]
        log = rows(conn, """
            SELECT polled_at, ok, ufc_http, espn_http, bouts_checked, errors, duration_ms
            FROM live_poll_log WHERE upcoming_event_id = %(e)s ORDER BY polled_at DESC LIMIT 200
        """, {"e": ev["id"]})
        bouts = rows(conn, """
            SELECT * FROM live_bouts WHERE upcoming_event_id = %(e)s
            ORDER BY bout_order DESC NULLS LAST, id
        """, {"e": ev["id"]})
    finally:
        conn.close()

    is_open = ev["opens"] <= now < ev["closes"]
    finished = live_ev is not None and live_ev["status"] == "complete"
    print()
    print(f"Event     {ev['event_name']} ({ev['id']}), {ev['bouts_on_card']} bouts on our card")
    print(f"          UFC.com fmid {ev['ufc_event_fmid'] if ev['ufc_event_fmid'] is not None else 'MISSING'}")
    window = ("card complete, polling stopped" if finished else "OPEN" if is_open
              else f"not open yet, opens {ago(now - ev['opens'])}" if now < ev["opens"] else "closed")
    print(f"Window    {window}")
    print(f"          opens {fmt(ev['opens'])}, hard cap {fmt(ev['closes'])}")
    if ev["ufc_event_fmid"] is None:
        problems.append("the event has no UFC.com fmid, so the poller cannot fetch its card")

    # Poller: Cloud Run's request log, which covers idle polls too.
    print()
    print("Poller    Cloud Run requests to /poll (one a minute, all day)")
    reqs = poll_requests(now - RECENT)
    if not reqs:
        reqs_hour = poll_requests(now - timedelta(hours=1))
        last = reqs_hour[0] if reqs_hour else None
    else:
        last = reqs[0]
    if last is None:
        print("          last request   none in the past hour")
        problems.append("Cloud Scheduler has not called the poller in the past hour")
    else:
        print(f"          last request   {fmt(last['at'], now)}, HTTP {last['status']}")
        if now - last["at"] > STALE_AFTER:
            problems.append(f"the poller's last request was {ago(now - last['at'])}")
    by_status: dict = {}
    for r in reqs:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    summary = ", ".join(f"{n} x HTTP {s}" for s, n in sorted(by_status.items(), key=lambda x: str(x[0]))) or "none"
    print(f"          last 15 min    {len(reqs)} requests: {summary}")
    bad = sum(n for s, n in by_status.items() if s != 200)
    if bad:
        problems.append(f"{bad} poller request(s) in the last 15 minutes did not return 200")
    try:
        job = gcloud("scheduler", "jobs", "describe", POLL_JOB, f"--location={REGION}")
        code = (job.get("status") or {}).get("code")
        print(f"          scheduler      {job.get('state')}, last attempt "
              f"{fmt(_ts(job['lastAttemptTime']), now) if job.get('lastAttemptTime') else 'never'}"
              f"{f', error code {code}' if code else ''}")
        if job.get("state") != "ENABLED":
            problems.append(f"Scheduler job {POLL_JOB} is {job.get('state')}")
    except CheckFailed as e:
        print(f"          scheduler      could not read: {e}")
        problems.append(str(e))

    # Poll log: written only while the window is open.
    print()
    print("Polls     live_poll_log (written only while the window is open)")
    if not log:
        print("          none yet" + ("" if is_open or finished else ", as expected before the window opens"))
        if is_open and now - ev["opens"] > STALE_AFTER:
            problems.append("the window is open but the poller has logged no poll for this event")
    else:
        p = log[0]
        print(f"          last poll      {fmt(p['polled_at'], now)}, {'ok' if p['ok'] else 'FAILED'}, "
              f"UFC.com HTTP {p['ufc_http']}, ESPN HTTP {p['espn_http']}, {p['bouts_checked']} bouts, {p['duration_ms']} ms")
        if is_open and not finished and now - p["polled_at"] > STALE_AFTER:
            problems.append(f"the window is open but the last logged poll was {ago(now - p['polled_at'])}")
        recent = [r for r in log if now - r["polled_at"] <= RECENT]
        failed = [r for r in recent if not r["ok"]]
        print(f"          last 15 min    {len(recent)} polls, {len(failed)} failed")
        errors, warnings = [], []
        for r in recent:
            e = r["errors"] or {}
            errors += [(r["polled_at"], x) for x in e.get("errors", [])]
            warnings += [(r["polled_at"], x) for x in e.get("warnings", [])]
        if errors:
            print(f"          errors         {len(errors)} in the last 15 min (newest first):")
            for t, x in errors[:10]:
                print(f"            {t:%H:%M:%S} UTC  {x}")
            problems.append(f"{len(errors)} poll error(s) in the last 15 minutes")
        else:
            print("          errors         none in the last 15 min")
        if warnings:
            print(f"          warnings       {len(warnings)} in the last 15 min (newest first):")
            for t, x in warnings[:5]:
                print(f"            {t:%H:%M:%S} UTC  {x}")
    if live_ev is not None:
        print(f"          UFC.com last ok {fmt(live_ev['last_ufc_ok_at'], now)}; "
              f"ESPN last ok {fmt(live_ev['last_espn_ok_at'], now)}; "
              f"consecutive failures {live_ev['consecutive_failures']}")
        if live_ev["consecutive_failures"]:
            problems.append(f"{live_ev['consecutive_failures']} consecutive failed poll(s)")

    # Bouts.
    print()
    finals = [b for b in bouts if b["status"] == "final"]
    held = [b for b in finals if b["hold_reason"]]
    counts: dict = {}
    for b in bouts:
        counts[b["status"]] = counts.get(b["status"], 0) + 1
    print(f"Bouts     {len(finals)} with a result ({len(finals) - len(held)} shown, {len(held)} held)"
          + (f"; by status: {', '.join(f'{n} {s}' for s, n in sorted(counts.items()))}" if bouts else "")
          + ("" if spoilers else "  [winners hidden; --spoilers shows them]"))
    if not bouts:
        print("          none yet" + ("" if is_open else ", as expected before the window opens"))
    for b in bouts:
        print(bout_line(b, spoilers))

    # Recorder.
    print()
    print(f"Recorder  Cloud Run job {RECORDER_JOB}")
    trigger_name = f"{RECORDER_JOB}-{ev['date_proper']:%b%d}".lower()
    try:
        trig = gcloud("scheduler", "jobs", "describe", trigger_name, f"--location={REGION}")
        print(f"          trigger        {trigger_name} {trig.get('state')}, schedule '{trig.get('schedule')}' "
              f"{trig.get('timeZone')}, next {fmt(_ts(trig['scheduleTime']), now) if trig.get('scheduleTime') else 'none'}")
        if trig.get("state") != "ENABLED":
            problems.append(f"recorder trigger {trigger_name} is {trig.get('state')}")
        recording = True
    except CheckFailed:
        # No trigger: no recording planned for this event, so none is expected.
        print(f"          trigger        {trigger_name} not found (deleted after the recording, or never made)")
        recording = False
    try:
        execs = gcloud("run", "jobs", "executions", "list", f"--job={RECORDER_JOB}", f"--region={REGION}", "--limit=1") or []
    except CheckFailed as e:
        execs = []
        print(f"          last execution could not read: {e}")
        problems.append(str(e))
    if execs:
        x = execs[0]
        st = x.get("status", {})
        conds = {c["type"]: c["status"] for c in st.get("conditions", [])}
        if st.get("runningCount"):
            state = "RUNNING"
        elif st.get("succeededCount"):
            state = "SUCCEEDED (exit 0)"
        elif st.get("failedCount"):
            state = "FAILED"
        elif st.get("cancelledCount"):
            state = "CANCELLED"
        else:
            state = f"pending (Completed={conds.get('Completed')})"
        created = _ts(x["metadata"]["creationTimestamp"])
        tonight = created >= ev["opens"] - timedelta(hours=1)
        print(f"          last execution {x['metadata']['name']} {state}, created {fmt(created, now)}"
              + ("" if tonight else "  [before this event; tonight's has not started]"))
        if st.get("completionTime"):
            print(f"                         finished {fmt(_ts(st['completionTime']), now)}")
        if tonight and state in ("FAILED", "CANCELLED"):
            problems.append(f"tonight's recorder execution {x['metadata']['name']} is {state}")
        if recording and is_open and not tonight and now - ev["opens"] > timedelta(minutes=20):
            problems.append("the window has been open 20 minutes and the recorder has not started tonight")

    print()
    if problems:
        print("Problems")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("No problems found.")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Fight-night health check of the live poller (read-only).")
    ap.add_argument("--event", help="upcoming event id (default: the open or next event)")
    ap.add_argument("--spoilers", action="store_true", help="show winners and methods")
    ap.add_argument("--check-login", action="store_true", help="only confirm the read-only preview login")
    args = ap.parse_args()
    try:
        if args.check_login:
            connect().close()
            print(f"Logged in as {ROLE}, read-only.")
            return 0
        return report(args.event, args.spoilers)
    except CheckFailed as e:
        print(f"Health check could not run: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
