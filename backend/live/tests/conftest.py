import os
import sys

_backend = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _backend not in sys.path:
    sys.path.insert(0, _backend)
