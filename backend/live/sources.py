"""live/sources.py - fetch UFC.com's event feed and ESPN's scoreboard, and normalise them.

UFC.com is the primary source; ESPN only cross-checks the winner. Both are
undocumented, so the parsers below are strict about what they accept as a
result and loud about anything they do not recognise.

Status values marked "observed" were seen in the Dec 5 2026 recording
(live_feed_snapshots, recording ufc-1352, kept as live/replay/fixtures/dec05_*).
Values marked PROVISIONAL have still not been seen: no bout was cancelled that
night.

The reveal gate (settings.live_reveal_gate) decides when a bout counts as
final here:
  "result" (default)  as soon as UFC.com's result field has an outcome for both
                      fighters and a method, in any bout status. Replaying Dec 5
                      poll by poll, 13 of 14 results showed before UFC.com's
                      Final (9 while Live, 4 while Over), a median 8.5 minutes
                      earlier (tests/test_dec05_recording.py).
  "final"             only once UFC.com's bout status is Final as well.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime

import requests

from core.config import settings

USER_AGENT = "KabesMaybes/0.1"   # plain on purpose: ESPN's CDN rejects User-Agents containing a URL
TIMEOUT_S = 15

# UFC.com bout Status -> our status
UFC_STATUS = {
    "Upcoming": "scheduled",     # observed
    "Live": "in_progress",       # observed: the bout is on (walkouts to the result)
    "Over": "in_progress",       # observed: fight over; had a complete result on all 108 Dec 5 bout-polls
    "Final": "final",            # observed: UFC.com's wrap-up, 4 to 25 minutes after the fight
    "Cancelled": "cancelled",    # PROVISIONAL
    "Canceled": "cancelled",     # PROVISIONAL
}
REVEAL_GATES = ("result", "final")
# UFC.com fighter Outcome -> our outcome; all observed on completed feeds
UFC_OUTCOMES = {"Win", "Loss", "Draw", "No Contest"}

ESPN_CANCELLED = {"STATUS_CANCELED", "STATUS_POSTPONED"}   # PROVISIONAL


@dataclass
class Fetched:
    ok: bool
    http_status: int | None
    doc: dict | None = None
    error: str | None = None


def _get(url: str) -> Fetched:
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_S)
    except requests.RequestException as e:
        return Fetched(False, None, error=f"{type(e).__name__}: {e}")
    if resp.status_code != 200:
        return Fetched(False, resp.status_code, error=f"HTTP {resp.status_code}")
    try:
        # JSON from the raw bytes, never resp.json(): that decodes by the
        # Content-Type charset, and a reply sent as text/plain would be read as
        # ISO-8859-1, garbling accented names. json.loads detects UTF-8 itself.
        return Fetched(True, 200, doc=json.loads(resp.content))
    except ValueError as e:
        return Fetched(False, 200, error=f"not JSON: {e}")


def fetch_ufc(fmid: int) -> Fetched:
    return _get(settings.live_ufc_feed_url.format(fmid=fmid))


def fetch_espn(day: date) -> Fetched:
    return _get(settings.live_espn_scoreboard_url.format(date=day.strftime("%Y%m%d")))


# --- names -----------------------------------------------------------------

def tokens(name: str) -> frozenset[str]:
    """Accent-folded lower-case words. "Jiří Procházka" -> {"jiri", "prochazka"}."""
    a = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return frozenset(re.sub(r"[^a-z ]", " ", a.lower()).split())


def _last_word(name: str) -> str | None:
    a = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z ]", " ", a.lower()).split()
    return words[-1] if words else None


def orientation(our_a: str, our_b: str, their_a: str, their_b: str) -> str | None:
    """'same' or 'swapped' when both of their fighters are ours, else None.

    A fighter matches when every word of one name is in the other, after
    folding accents: "Jiří Procházka" matches "Jiri Prochazka" and a
    single-name fighter matches with or without a family name. Both feeds give
    first names, so "Jean Silva" and "Bruno Silva" never match each other.

    Failing that, a bout still matches when one fighter matches that way and
    the other shares only a family name: on Dec 5 2026 ESPN spelled
    "Mahammadali Osmanli" as "Mehemmedeli Osmanli". Callers pair a bout only
    when exactly one bout matches, so two bouts this loose rule both fit pair
    nothing.
    """
    def same(x: str, y: str) -> bool:
        tx, ty = tokens(x), tokens(y)
        return bool(tx) and bool(ty) and (tx <= ty or ty <= tx)

    def family(x: str, y: str) -> bool:
        lx = _last_word(x)
        return lx is not None and lx == _last_word(y) and len(tokens(x)) > 1 and len(tokens(y)) > 1

    if same(our_a, their_a) and same(our_b, their_b):
        return "same"
    if same(our_a, their_b) and same(our_b, their_a):
        return "swapped"
    if (same(our_a, their_a) and family(our_b, their_b)) or (family(our_a, their_a) and same(our_b, their_b)):
        return "same"
    if (same(our_a, their_b) and family(our_b, their_a)) or (family(our_a, their_b) and same(our_b, their_a)):
        return "swapped"
    return None


# --- UFC.com ---------------------------------------------------------------

@dataclass
class UfcBout:
    fight_id: int
    order: int
    segment: str | None
    segment_start: datetime | None
    name_a: str
    name_b: str
    last_a: str
    last_b: str
    raw_status: str
    status: str                       # scheduled | in_progress | final | cancelled (after the reveal gate)
    outcome_a: str | None             # Win | Loss | Draw | No Contest
    outcome_b: str | None
    method: str | None
    end_round: int | None
    end_time: str | None


def _ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def parse_ufc(doc: dict, gate: str | None = None) -> tuple[list[UfcBout], int | None, int | None, list[str]]:
    """(bouts, live fight id, live round, warnings). Raises ValueError on a malformed document.

    gate: "result" or "final" (default settings.live_reveal_gate); see the module docstring.
    """
    gate = gate or settings.live_reveal_gate
    if gate not in REVEAL_GATES:
        raise ValueError(f"unknown reveal gate {gate!r}, expected one of {REVEAL_GATES}")
    try:
        event = doc["LiveEventDetail"]
        card = event["FightCard"]
    except (KeyError, TypeError) as e:
        raise ValueError(f"UFC.com document without LiveEventDetail.FightCard ({e})") from e
    try:
        return _parse_ufc_card(event, card, gate)
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"UFC.com bout in an unknown shape ({type(e).__name__}: {e})") from e


def _parse_ufc_card(event: dict, card: list, gate: str) -> tuple[list[UfcBout], int | None, int | None, list[str]]:
    warnings: list[str] = []
    bouts = []
    for f in card:
        fighters = f.get("Fighters") or []
        if len(fighters) != 2:
            warnings.append(f"bout {f.get('FightId')}: {len(fighters)} fighters, skipped")
            continue
        names = [f"{x['Name'].get('FirstName') or ''} {x['Name'].get('LastName') or ''}".strip() for x in fighters]
        outcomes = [(x.get("Outcome") or {}).get("Outcome") for x in fighters]
        raw = f.get("Status") or ""
        status = UFC_STATUS.get(raw)
        if status is None:
            warnings.append(f"bout {f['FightId']}: unrecognised UFC.com status {raw!r}, treated as in progress")
            status = "in_progress"
        result = f.get("Result") or {}
        complete = all(o in UFC_OUTCOMES for o in outcomes) and bool(result.get("Method"))
        if status == "final" and not complete:
            # Final without a complete result is not a result. Wait for it.
            warnings.append(f"bout {f['FightId']}: Final without outcome and method yet, held as in progress")
            status = "in_progress"
        elif complete and gate == "result" and status in ("scheduled", "in_progress"):
            status = "final"
        bouts.append(UfcBout(
            fight_id=int(f["FightId"]), order=int(f.get("FightOrder") or 0),
            segment=f.get("CardSegment"), segment_start=_ts(f.get("CardSegmentStartTime")),
            name_a=names[0], name_b=names[1],
            last_a=fighters[0]["Name"].get("LastName") or names[0],
            last_b=fighters[1]["Name"].get("LastName") or names[1],
            raw_status=raw, status=status,
            outcome_a=outcomes[0] if status == "final" else None,
            outcome_b=outcomes[1] if status == "final" else None,
            method=result.get("Method") if status == "final" else None,
            end_round=result.get("EndingRound") if status == "final" else None,
            end_time=result.get("EndingTime") if status == "final" else None,
        ))
    live_fight = event.get("LiveFightId")
    return bouts, (int(live_fight) if live_fight else None), event.get("LiveRoundNumber"), warnings


# --- ESPN ------------------------------------------------------------------

@dataclass
class EspnBout:
    comp_id: str
    name_a: str
    name_b: str
    state: str            # pre | in | post
    status_name: str
    winner_a: bool
    winner_b: bool

    @property
    def cancelled(self) -> bool:
        return self.status_name in ESPN_CANCELLED

    @property
    def posted(self) -> bool:
        return self.state == "post" and not self.cancelled


def parse_espn(doc: dict) -> list[EspnBout]:
    """ESPN's bouts. Raises ValueError on a document in a shape this does not know."""
    out = []
    try:
        for e in doc.get("events", []):
            for c in e.get("competitions", []):
                comp = c.get("competitors") or []
                if len(comp) != 2:
                    continue
                st = (c.get("status") or {}).get("type") or {}
                out.append(EspnBout(
                    comp_id=str(c.get("id")),
                    name_a=comp[0]["athlete"]["displayName"], name_b=comp[1]["athlete"]["displayName"],
                    state=st.get("state", ""), status_name=st.get("name", ""),
                    winner_a=bool(comp[0].get("winner")), winner_b=bool(comp[1].get("winner")),
                ))
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"{type(e).__name__}: {e}") from e
    return out


def read_espn(fetched: Fetched) -> tuple[list[EspnBout] | None, str | None]:
    """(bouts, None), or (None, why ESPN cannot cross-check this poll).

    An unreadable reply counts as ESPN unavailable: it never stops UFC.com's
    statuses and results from being recorded.
    """
    if not fetched.ok:
        return None, fetched.error
    try:
        return parse_espn(fetched.doc), None
    except ValueError as e:
        return None, str(e)


def now_from_clock() -> datetime:
    """The poller's clock: real UTC time, or the replay server's when LIVE_CLOCK_URL is set."""
    from datetime import timezone
    if not settings.live_clock_url:
        return datetime.now(timezone.utc)
    for attempt in range(3):
        try:
            resp = requests.get(settings.live_clock_url, timeout=5)
            return _ts(resp.json()["now"])
        except (requests.RequestException, ValueError, KeyError):
            time.sleep(0.5)
    raise RuntimeError(f"replay clock at {settings.live_clock_url} did not answer")
