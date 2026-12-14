"""live/service.py - the poller as a tiny private web service, for Cloud Scheduler.

The same Docker image as the API, run as a separate Cloud Run service
(kabes-maybes-live-poller) with no public access, so only Cloud Scheduler's
service account can call it, every minute of every day. Outside an event
window a poll is one read (live/poller.py). While a card is under way one
request polls every LIVE_FAST_POLL_SECONDS (10) for the rest of its minute
(poll_minute). The public API stays read-only.

    POST /poll -> 200 with the last poll's summary and how many polls ran, or
                  500 when anything went wrong, so Cloud Scheduler records the
                  run as failed.

Run locally from backend/:
    uvicorn live.service:app --port 8090
"""

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from live.poller import PollFailed, poll_minute

app = FastAPI(title="Kabe's Maybes live poller", docs_url=None, redoc_url=None)


@app.post("/poll")
def poll():
    try:
        return poll_minute()
    except PollFailed as e:
        return JSONResponse(status_code=500, content={"ok": False, "errors": str(e).split("; ")})
