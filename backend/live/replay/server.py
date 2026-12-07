"""live/replay/server.py - serve a rebuilt event's feeds from a local fake server.

The poller reads UFC.com and ESPN through URL templates in settings
(LIVE_UFC_FEED_URL, LIVE_ESPN_SCOREBOARD_URL) and reads the time from
LIVE_CLOCK_URL when it is set. Point all three here and the poller replays the
event without knowing it is a replay.

The replay clock starts at the window's opening (15 minutes before the first
section) and runs --minutes of wall time to the window's end, so a 6.5-hour
card replays in about 10 minutes at the default. The event is shifted to
today's date (same times of day), so the site lists it as today's card.

Routes, matching the real sources' paths:
    GET /api/v3/event/live/<fmid>.json             UFC.com event feed
    GET /apis/site/v2/sports/mma/ufc/scoreboard    ESPN scoreboard (?dates= ignored)
    GET /replay/clock                              {"now", "speed", "scenario", ...}

Recorded mode (--recording dec05) serves a real night instead, as recorded
(live/replay/recording.py): each request gets the reply the recorder stored
for that minute, error replies included, on the event's own dates. With
--wall-start the clock runs from that wall-clock time rather than from when the
process started, so a restarted Cloud Run instance resumes the same replay.

Run from backend/:
    python -m live.replay.server                       # base replay, 10 minutes
    python -m live.replay.server --recording dec05 --minutes 78 --host 0.0.0.0
    python -m live.replay.server --scenario draw --minutes 5
    python -m live.replay.server --scenario sources_disagree --minutes 30 --start-at 18:30
    python -m live.replay.server --list
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from datetime import time as time_of_day
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from live.replay import recording as recorded
from live.replay.rebuild import iso, load_nov21
from live.replay.scenarios import Scenario, ScenarioFeeds, available

FMID = 1348   # the event the fixtures hold; the seed stores it on the replay card


class ReplayClock:
    def __init__(self, start: datetime, end: datetime, wall_minutes: float, begin_at: datetime | None = None,
                 wall_start: datetime | None = None):
        """Runs start..end in wall_minutes. begin_at, if given, is the event time the clock starts from;
        wall_start, if given, is the wall-clock time the replay started (default: now)."""
        self.start, self.end = start, end
        self.speed = (end - start).total_seconds() / (wall_minutes * 60)
        offset = (begin_at - start).total_seconds() if begin_at else 0.0
        started = wall_start.timestamp() if wall_start else time.time()
        self.wall0 = started - offset / self.speed

    def now(self) -> datetime:
        elapsed = max(0.0, time.time() - self.wall0) * self.speed
        t = self.start.timestamp() + elapsed
        return datetime.fromtimestamp(min(t, self.end.timestamp()), tz=timezone.utc)

    @property
    def finished(self) -> bool:
        return self.now() >= self.end


@dataclass(frozen=True)
class Correction:
    """UFC.com first posts a bout's method wrongly, then fixes it: from `start`
    to `end` (event time, UTC, on the recording's date) the bout's method reads
    `method`, then the recorded one again. ESPN cross-checks only the winner, so
    nothing is held and the page shows a corrected result."""
    fight_id: int
    start: time_of_day
    end: time_of_day
    method: str


# Dec 5 had no correction. Hussein vs. Sosa's unanimous decision, posted at
# 17:46, reads as a split decision for its first 8 minutes.
CORRECTIONS = {"dec05": Correction(13256, time_of_day(17, 46), time_of_day(17, 54), "Decision - Split")}


class RecordedFeeds:
    """serve() for a recording: the reply stored at or before now, as (status, body text)."""

    def __init__(self, rec: recorded.Recording, correction: Correction | None = None):
        self.rec = rec
        self.correction = correction

    def serve(self, source: str, now: datetime) -> tuple[int, object]:
        r = self.rec.at(source, now)
        if r is None:
            return 503, {"error": "replay clock is before the first recorded reply"}
        if r.http_status != 200:
            return r.http_status or 504, {"error": r.error or "recorded failure"}
        c = self.correction
        if source == "ufc" and c and c.start <= now.time() < c.end:
            doc = json.loads(r.body)
            for f in doc["LiveEventDetail"]["FightCard"]:
                if int(f["FightId"]) == c.fight_id and (f.get("Result") or {}).get("Method"):
                    f["Result"]["Method"] = c.method
            return 200, doc
        return 200, RawBody(r.body)


class RawBody(str):
    """A reply body sent exactly as recorded, not re-encoded."""


def make_handler(feeds, clock: ReplayClock, scenario: Scenario | None, fmid: int = FMID):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: object):
            if isinstance(body, RawBody):
                payload = body.encode("utf-8")
            else:
                payload = json.dumps(body, ensure_ascii=False).encode() if body is not None else b""
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            now = clock.now()
            path = self.path.split("?", 1)[0]
            m = re.fullmatch(r"/api/v3/event/live/(\d+)\.json", path)
            if m:
                if int(m.group(1)) != fmid:
                    return self._send(404, {"error": f"replay serves event {fmid} only"})
                return self._send(*feeds.serve("ufc", now))
            if path == "/apis/site/v2/sports/mma/ufc/scoreboard":
                return self._send(*feeds.serve("espn", now))
            if path == "/replay/clock":
                return self._send(200, {"now": iso(now), "speed": clock.speed,
                                        "scenario": scenario.name if scenario else "recording",
                                        "window": [iso(clock.start), iso(clock.end)],
                                        "finished": clock.finished})
            return self._send(404, {"error": "unknown path"})

        def log_message(self, fmt, *args):
            print(f"[replay {iso(clock.now())[11:16]}Z] {fmt % args}", flush=True)

    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenario", default="base", choices=available())
    ap.add_argument("--minutes", type=float, default=10, help="wall-clock length of the whole replay (default 10)")
    ap.add_argument("--start-at", metavar="HH:MM",
                    help="start the clock at this event time (UTC) instead of the window's opening, e.g. 18:30")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8765)))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--recording", help="serve a recorded night (e.g. dec05) instead of the Nov 21 rebuild")
    ap.add_argument("--today", action="store_true",
                    help="with --recording: move the night to today's date (UTC), as seed.py --recording does")
    ap.add_argument("--inject-correction", action="store_true",
                    help="with --recording: post one result wrongly at first, then correct it (see CORRECTIONS)")
    ap.add_argument("--wall-start", metavar="ISO",
                    help="wall-clock time the replay started (UTC ISO); default now. Survives restarts")
    ap.add_argument("--list", action="store_true", help="list scenarios and exit")
    args = ap.parse_args()

    if args.list:
        for name in available():
            print(f"{name:18} {Scenario.load(name).description}")
        return

    wall_start = datetime.fromisoformat(args.wall_start) if args.wall_start else None
    if args.recording:
        rec = recorded.load(args.recording)
        if args.today:
            rec = recorded.shifted(rec, datetime.now(timezone.utc).date())
        correction = CORRECTIONS.get(args.recording) if args.inject_correction else None
        if args.inject_correction and not correction:
            ap.error(f"no correction defined for recording {args.recording}")
        # Run 30 minutes past the last reply (which keeps being served), so the
        # poller can see the card settle through its 20-minute grace period.
        start = rec.ufc[0].at.replace(second=0, microsecond=0)
        end = rec.ufc[-1].at + timedelta(minutes=30)
        clock = ReplayClock(start, end, args.minutes, wall_start=wall_start)
        server = ThreadingHTTPServer((args.host, args.port), make_handler(RecordedFeeds(rec, correction), clock, None, rec.fmid))
        print(f"Replaying recording {args.recording} (UFC event {rec.fmid}) on {args.host}:{args.port}: "
              f"{iso(start)} to {iso(end)} at {clock.speed:.1f}x, about {args.minutes:g} minutes", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return

    today = datetime.now(timezone.utc).date()
    rebuild = load_nov21()
    rebuild = load_nov21(shift_days=(today - rebuild.window_start.date()).days)
    scenario = Scenario.load(args.scenario)
    start, end = rebuild.shifted_window
    begin_at = None
    if args.start_at:
        hh, mm = (int(x) for x in args.start_at.split(":"))
        begin_at = start.replace(hour=hh, minute=mm, second=0)
        if not start <= begin_at < end:
            ap.error(f"--start-at must fall inside the window {iso(start)[11:16]}-{iso(end)[11:16]} UTC")
    clock = ReplayClock(start, end, args.minutes, begin_at, wall_start)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(ScenarioFeeds(rebuild, scenario), clock, scenario))
    print(f"Replaying UFC event {FMID} ({args.scenario}) on 127.0.0.1:{args.port}: "
          f"{iso(start)} to {iso(end)} at {clock.speed:.0f}x, about {args.minutes:g} minutes", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
