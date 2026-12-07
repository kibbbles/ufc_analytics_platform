"""live/replay/recording.py - real fight-night recordings as replay fixtures.

record_live_feeds.py stored every UFC.com and ESPN reply of a card, once a
minute, in live_feed_snapshots. Exported here, a recording replays exactly what
the poller would have read that night, error replies included, with no
reconstruction. That makes it the stronger fixture: the Nov 21 rebuild
(rebuild.py) is still useful for hand-made scenarios, but its in-progress
states are inferred.

Fixtures, per recording, in live/replay/fixtures/:
    <name>_feeds.jsonl.xz   one JSON line per poll and source:
                            {"at", "source": "ufc" | "espn", "http_status", "error", "body"}
                            body is the reply text exactly as received; null on an
                            error, and on a reply identical to the last one (the
                            recorder stores a body only when it changed): load()
                            carries the last body forward for those
    <name>_card.json        our card that night: the upcoming_events row and its
                            upcoming_fights (names, positions, section times)

Export (reads production, read-only; run from backend/):
    python -m live.replay.recording export ufc-1352 dec05 --event H3E2AS
"""

from __future__ import annotations

import argparse
import gzip
import json
import lzma
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from live.replay.rebuild import FIXTURES

SOURCES = {"ufc_feed": "ufc", "espn_scoreboard": "espn"}


@dataclass(frozen=True)
class Reply:
    at: datetime
    http_status: int | None
    error: str | None
    body: str | None


@dataclass
class Recording:
    name: str
    card: dict
    ufc: list[Reply]
    espn: list[Reply]

    @property
    def fmid(self) -> int:
        return int(self.card["event"]["ufc_event_fmid"])

    @property
    def event_date(self) -> date:
        return date.fromisoformat(self.card["event"]["date_proper"])

    def polls(self) -> list[tuple[datetime, Reply, Reply | None]]:
        """(time, UFC.com reply, ESPN reply) per poll, in order. The recorder
        fetched both each minute, UFC.com first; ESPN's is paired by minute."""
        espn_by_minute = {r.at.replace(second=0, microsecond=0): r for r in self.espn}
        return [(u.at, u, espn_by_minute.get(u.at.replace(second=0, microsecond=0))) for u in self.ufc]

    def at(self, source: str, now: datetime) -> Reply | None:
        """The latest reply of a source at or before now (what a feed would serve then)."""
        replies = self.ufc if source == "ufc" else self.espn
        latest = None
        for r in replies:
            if r.at > now:
                break
            latest = r
        return latest


def shifted(rec: Recording, to: date) -> Recording:
    """The recording moved to another day: reply times, the card, and the event's
    date inside every body. For local previews, where the site only lists cards
    dated from yesterday on and the poller only polls cards near its clock's
    date. Other dates in the bodies (ESPN's season calendar) are left alone."""
    old = rec.event_date
    days = timedelta(days=(to - old).days)
    a, b = old.isoformat(), to.isoformat()

    def move(r: Reply) -> Reply:
        return Reply(r.at + days, r.http_status, r.error, r.body.replace(a, b) if r.body else r.body)

    card = json.loads(json.dumps(rec.card).replace(a, b))
    return Recording(rec.name, card, [move(r) for r in rec.ufc], [move(r) for r in rec.espn])


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value)


def load(name: str) -> Recording:
    lines = lzma.decompress((FIXTURES / f"{name}_feeds.jsonl.xz").read_bytes()).decode("utf-8").splitlines()
    replies: dict[str, list[Reply]] = {"ufc": [], "espn": []}
    for line in lines:
        d = json.loads(line)
        replies[d["source"]].append(Reply(_ts(d["at"]), d["http_status"], d["error"], d["body"]))
    _fill_unchanged(name, replies)
    card = json.loads((FIXTURES / f"{name}_card.json").read_text(encoding="utf-8"))
    return Recording(name, card, replies["ufc"], replies["espn"])


def load_from_db(recording: str) -> Recording:
    """A recording straight from live_feed_snapshots (read-only), with no card."""
    from sqlalchemy import text

    from db.database import engine

    replies: dict[str, list[Reply]] = {"ufc": [], "espn": []}
    with engine.connect() as conn:
        for source, at, status, error, body in conn.execute(text("""
            SELECT source, fetched_at, http_status, error, body_gz
            FROM live_feed_snapshots WHERE recording = :r ORDER BY fetched_at, id
        """), {"r": recording}):
            replies[SOURCES[source]].append(
                Reply(at, status, error, gzip.decompress(body).decode("utf-8") if body else None))
    if not replies["ufc"]:
        raise SystemExit(f"no rows for recording {recording!r}")
    _fill_unchanged(recording, replies)
    return Recording(recording, {"event": {}, "fights": []}, replies["ufc"], replies["espn"])


def _fill_unchanged(name: str, replies: dict[str, list[Reply]]) -> None:
    for source, rs in replies.items():
        rs.sort(key=lambda r: r.at)
        last = None
        for i, r in enumerate(rs):
            if r.http_status == 200 and r.body is None:
                if last is None:
                    raise ValueError(f"{name} {source} {r.at}: unchanged reply before any body")
                rs[i] = Reply(r.at, r.http_status, r.error, last)
            elif r.body is not None:
                last = r.body


def export(recording: str, name: str, event_id: str) -> None:
    from sqlalchemy import text

    from db.database import engine

    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT source, fetched_at, http_status, error, body_gz
            FROM live_feed_snapshots WHERE recording = :r ORDER BY fetched_at, id
        """), {"r": recording}).all()
        event = conn.execute(text("""
            SELECT id, event_name, date_proper, ufc_event_fmid FROM upcoming_events WHERE id = :e
        """), {"e": event_id}).mappings().one()
        fights = conn.execute(text("""
            SELECT id, fighter_a_name, fighter_b_name, position, section_start_at, weight_class, is_title_fight
            FROM upcoming_fights WHERE event_id = :e AND (archived IS NULL OR archived = FALSE)
            ORDER BY position NULLS LAST, id
        """), {"e": event_id}).mappings().all()
    if not rows:
        raise SystemExit(f"no rows for recording {recording!r}")

    lines = []
    for source, at, status, error, body in rows:
        lines.append(json.dumps({
            "at": at.isoformat(), "source": SOURCES[source], "http_status": status, "error": error,
            "body": gzip.decompress(body).decode("utf-8") if body else None,
        }, ensure_ascii=False))
    feeds = FIXTURES / f"{name}_feeds.jsonl.xz"
    feeds.write_bytes(lzma.compress(("\n".join(lines) + "\n").encode("utf-8"), preset=9 | lzma.PRESET_EXTREME))

    def plain(r):
        return {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in dict(r).items()}

    card = {"recording": recording, "event": plain(event), "fights": [plain(f) for f in fights]}
    (FIXTURES / f"{name}_card.json").write_text(json.dumps(card, indent=1, ensure_ascii=False) + "\n",
                                                encoding="utf-8")
    print(f"{recording}: {len(rows)} replies -> {feeds.name} ({feeds.stat().st_size // 1024} KB); "
          f"{len(fights)} bouts of {event['event_name']} -> {name}_card.json")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export", help="export a recording and our card from production (read-only)")
    ex.add_argument("recording", help="live_feed_snapshots.recording, e.g. ufc-1352")
    ex.add_argument("name", help="fixture name, e.g. dec05")
    ex.add_argument("--event", required=True, help="upcoming_events.id of the card")
    args = ap.parse_args()
    export(args.recording, args.name, args.event)


if __name__ == "__main__":
    main()
