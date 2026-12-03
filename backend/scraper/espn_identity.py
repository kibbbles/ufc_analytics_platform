"""
Which fighter_details row is an ESPN athlete? Decided at run time, stored nowhere.

The ESPN fallback (espn_upcoming.py) matches a fighter only on an exact name and
an exact date of birth, both from ESPN's athlete record, against
fighter_details + fighter_tott. A name alone never matches: UFC 332's Anthony
Romero was a debutant who shared a name with a fighter already in the database,
and matching on the name predicted him with the other man's record.

On the 2026 cards this matched 646 of the 656 fighters we hold. The other 10
have a date of birth that differs between ESPN and fighter_tott; the fallback
logs both dates for every fighter it cannot match, so the wrong source can be
found. fighter_details.espn_id (migration 019) is reserved and not written.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date


def compact(name: str) -> str:
    """Accent-folded letters only, so "YiSak Lee", "Yi Sak Lee" and "Yi-Sak Lee" agree."""
    folded = unicodedata.normalize('NFKD', name or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z]', '', folded)


@dataclass(frozen=True)
class Fighter:
    id: str
    name: str
    url: str | None
    dob: date | None


@dataclass(frozen=True)
class Match:
    fighter: Fighter | None
    reason: str                     # why there is no match; '' when matched
    our_dobs: tuple[date | None, ...]  # dates of birth of every fighter with this name


class FighterIndex:
    """Our fighters, looked up by compact name."""

    def __init__(self, fighters: list[Fighter]):
        self.by_name: dict[str, list[Fighter]] = {}
        for f in fighters:
            self.by_name.setdefault(compact(f.name), []).append(f)

    @classmethod
    def load(cls, conn) -> 'FighterIndex':
        from sqlalchemy import text
        rows = conn.execute(text("""
            SELECT fd.id, fd."FIRST", fd."LAST", fd."URL", MIN(ft.dob_date) AS dob
            FROM fighter_details fd
            LEFT JOIN fighter_tott ft ON ft.fighter_id = fd.id
            GROUP BY fd.id, fd."FIRST", fd."LAST", fd."URL"
        """)).fetchall()
        return cls([
            Fighter(id=r[0], name=f"{r[1] or ''} {r[2] or ''}".strip(), url=r[3], dob=r[4])
            for r in rows
        ])

    def match(self, name: str, dob: date | None) -> Match:
        """The one fighter with exactly this name and date of birth."""
        named = self.by_name.get(compact(name), [])
        dobs = tuple(f.dob for f in named)
        if not named:
            return Match(None, 'no fighter with this name (debut, or new to the database)', dobs)
        if dob is None:
            return Match(None, 'ESPN has no date of birth to confirm the name', dobs)
        same = [f for f in named if f.dob == dob]
        if not same:
            return Match(None, 'name matches, date of birth does not', dobs)
        if len(same) > 1:
            return Match(None, f'{len(same)} fighters share this name and date of birth', dobs)
        return Match(same[0], '', dobs)
