"""core/readiness.py - Whether this instance has warmed its caches.

The style percentiles and the betting picks take up to ~35 s to build on a
fresh Cloud Run instance. Cloud Run's startup probe polls /health/ready and
sends no traffic until this is set, so no visitor waits for (or times out
on) a cold build. It is set when warming finishes, whether or not it
succeeded: a failed build is retried on the first request instead, and must
not keep a new revision from ever starting.
"""

import threading

caches_warmed = threading.Event()
