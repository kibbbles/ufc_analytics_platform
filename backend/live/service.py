"""live/service.py - the poller as a tiny private web service, for Cloud Scheduler.

Not deployed yet. The plan: the same Docker image as
the API, run as a separate Cloud Run service with no public access, so only
Cloud Scheduler's service account can call it, every minute on Saturdays and
Sundays UTC. The public API stays read-only.

    POST /poll -> 200 with a summary, or 500 when anything went wrong, so
                  Cloud Scheduler records the run as failed.

Run locally from backend/:
    uvicorn live.service:app --port 8090
"""

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from live.poller import PollFailed, poll_once

app = FastAPI(title="Kabe's Maybes live poller", docs_url=None, redoc_url=None)


@app.post("/poll")
def poll():
    try:
        return poll_once()
    except PollFailed as e:
        return JSONResponse(status_code=500, content={"ok": False, "errors": str(e).split("; ")})
