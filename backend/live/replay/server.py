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

Run from backend/:
    python -m live.replay.server                       # base replay, 10 minutes
    python -m live.replay.server --scenario draw --minutes 5
    python -m live.replay.server --scenario sources_disagree --minutes 30 --start-at 18:30
    python -m live.replay.server --list
"""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from live.replay.rebuild import iso, load_nov21
from live.replay.scenarios import Scenario, ScenarioFeeds, available

FMID = 1348   # the event the fixtures hold; the seed stores it on the replay card


class ReplayClock:
    def __init__(self, start: datetime, end: datetime, wall_minutes: float, begin_at: datetime | None = None):
        """Runs start..end in wall_minutes. begin_at, if given, is the event time the clock starts from."""
        self.start, self.end = start, end
        self.speed = (end - start).total_seconds() / (wall_minutes * 60)
        offset = (begin_at - start).total_seconds() if begin_at else 0.0
        self.wall0 = time.monotonic() - offset / self.speed

    def now(self) -> datetime:
        elapsed = (time.monotonic() - self.wall0) * self.speed
        t = self.start.timestamp() + elapsed
        return datetime.fromtimestamp(min(t, self.end.timestamp()), tz=timezone.utc)

    @property
    def finished(self) -> bool:
        return self.now() >= self.end


def make_handler(feeds: ScenarioFeeds, clock: ReplayClock, scenario: Scenario):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: dict | None):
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
                if int(m.group(1)) != FMID:
                    return self._send(404, {"error": f"replay serves event {FMID} only"})
                down = feeds.outage("ufc", now)
                return self._send(down, None) if down else self._send(200, feeds.ufc(now))
            if path == "/apis/site/v2/sports/mma/ufc/scoreboard":
                down = feeds.outage("espn", now)
                return self._send(down, None) if down else self._send(200, feeds.espn(now))
            if path == "/replay/clock":
                return self._send(200, {"now": iso(now), "speed": clock.speed, "scenario": scenario.name,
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
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--list", action="store_true", help="list scenarios and exit")
    args = ap.parse_args()

    if args.list:
        for name in available():
            print(f"{name:18} {Scenario.load(name).description}")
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
    clock = ReplayClock(start, end, args.minutes, begin_at)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(ScenarioFeeds(rebuild, scenario), clock, scenario))
    print(f"Replaying UFC event {FMID} ({args.scenario}) on 127.0.0.1:{args.port}: "
          f"{iso(start)} to {iso(end)} at {clock.speed:.0f}x, about {args.minutes:g} minutes", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
