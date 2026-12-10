"""live/replay/scenarios.py - hand-edited situations layered over the rebuilt Nov 21 feeds.

Each scenarios/<name>.json holds hand-written bout JSON in the real feed shapes
and says when it applies, anchored to one bout's own timeline:

    {
      "name": "draw",
      "description": "...",
      "edits":   [{"source": "ufc" | "espn", "fight_id": 13199,
                   "from": "results", "offset_minutes": 0, "until_minutes": null,
                   "bout": {...fields merged into that bout...}}],
      "remove":  [{"source": "ufc" | "espn", "fight_id": 13200, "from": "window_start"}],
      "outages": [{"source": "ufc", "fight_id": 13195, "from": "fight_over",
                   "offset_minutes": -5, "minutes": 12, "http_status": 503}],
      "bad_replies": [{"source": "espn", "fight_id": 13194, "from": "results",
                       "offset_minutes": -5, "minutes": 12, "body": {...}}]
    }

"from" is "window_start" or a tracking type on that bout ("fight_open",
"fight_over", "results", "unofficial_winner", "fight_complete"). Edits merge
into the real bout (see _merge), so each one states only what it changes. The
ESPN side is addressed by the UFC FightId too, through the rebuild's name match.
A bad reply is served with HTTP 200 and its "body" in place of the document.
serve() is what the replay server sends, and what the tests read.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from live.replay.rebuild import Rebuild, ts

SCENARIOS = Path(__file__).parent / "scenarios"


def _merge(base: dict, patch: dict) -> dict:
    """Dicts merge key by key. A list of dicts the same length as the original
    merges element by element (so a scenario can set each fighter's Outcome
    without restating the fighter); any other value replaces the original."""
    for k, v in patch.items():
        old = base.get(k)
        if isinstance(v, dict) and isinstance(old, dict):
            _merge(old, v)
        elif (isinstance(v, list) and isinstance(old, list) and len(v) == len(old)
              and all(isinstance(x, dict) for x in v + old)):
            for o, n in zip(old, v):
                _merge(o, n)
        else:
            base[k] = copy.deepcopy(v)
    return base


@dataclass
class Scenario:
    name: str = "base"
    description: str = "The rebuilt Nov 21 card with no edits."
    edits: list = field(default_factory=list)
    remove: list = field(default_factory=list)
    outages: list = field(default_factory=list)
    bad_replies: list = field(default_factory=list)

    @classmethod
    def load(cls, name: str) -> "Scenario":
        if name == "base":
            return cls()
        data = json.loads((SCENARIOS / f"{name}.json").read_text(encoding="utf-8"))
        return cls(name=data["name"], description=data["description"], edits=data.get("edits", []),
                   remove=data.get("remove", []), outages=data.get("outages", []),
                   bad_replies=data.get("bad_replies", []))


def available() -> list[str]:
    return ["base"] + sorted(p.stem for p in SCENARIOS.glob("*.json"))


class ScenarioFeeds:
    """The rebuilt feeds at a given (shifted) time, with a scenario applied."""

    def __init__(self, rebuild: Rebuild, scenario: Scenario):
        self.r = rebuild
        self.s = scenario

    def _anchor(self, spec: dict) -> datetime:
        """When a spec's window opens, in shifted time."""
        if spec["from"] == "window_start":
            base = self.r.window_start
        else:
            bout = next(f for f in self.r.ufc_final["LiveEventDetail"]["FightCard"]
                        if f["FightId"] == spec["fight_id"])
            kind = spec["from"]
            stamps = [ts(t["Timestamp"]) for t in bout["FightNightTracking"]
                      if t["Type"] == kind or (kind == "unofficial_winner" and t["Type"].startswith(kind))]
            if not stamps:
                raise ValueError(f"bout {spec['fight_id']} has no '{kind}' timestamp")
            base = min(stamps)
        return self.r.shifted(base) + timedelta(minutes=spec.get("offset_minutes", 0))

    def _active(self, spec: dict, now: datetime, length_key: str = "until_minutes") -> bool:
        start = self._anchor(spec)
        if now < start:
            return False
        length = spec.get(length_key)
        return length is None or now < start + timedelta(minutes=length)

    def outage(self, source: str, now: datetime) -> int | None:
        """The HTTP status to serve instead of a document, if this source is down now."""
        for o in self.s.outages:
            if o["source"] == source and self._active(o, now, "minutes"):
                return o.get("http_status", 503)
        return None

    def serve(self, source: str, now: datetime) -> tuple[int, object]:
        """(HTTP status, body) for one request to "ufc" or "espn"; body None for an empty reply."""
        down = self.outage(source, now)
        if down:
            return down, None
        for b in self.s.bad_replies:
            if b["source"] == source and self._active(b, now, "minutes"):
                return 200, copy.deepcopy(b["body"])
        return 200, self.ufc(now) if source == "ufc" else self.espn(now)

    def ufc(self, now: datetime) -> dict:
        doc = self.r.ufc_at(now)
        card = doc["LiveEventDetail"]["FightCard"]
        for rm in self.s.remove:
            if rm["source"] == "ufc" and self._active(rm, now):
                card[:] = [f for f in card if f["FightId"] != rm["fight_id"]]
        for ed in self.s.edits:
            if ed["source"] == "ufc" and self._active(ed, now):
                for f in card:
                    if f["FightId"] == ed["fight_id"]:
                        _merge(f, ed["bout"])
        return doc

    def espn(self, now: datetime) -> dict:
        doc = self.r.espn_at(now)
        by_fight = {v: k for k, v in self.r.espn_match.items()}
        for e in doc.get("events", []):
            comps = e.get("competitions", [])
            for rm in self.s.remove:
                if rm["source"] == "espn" and self._active(rm, now):
                    comps[:] = [c for c in comps if c["id"] != by_fight.get(rm["fight_id"])]
            for ed in self.s.edits:
                if ed["source"] == "espn" and self._active(ed, now):
                    for c in comps:
                        if c["id"] == by_fight.get(ed["fight_id"]):
                            _merge(c, ed["bout"])
        return doc
