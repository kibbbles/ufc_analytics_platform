"""
round_renumbering.py - renumber fight_stats ROUND labels to 1..N per fight and fighter.

Since UFCStats changed its fight page shape in Nov 2026, the scraper's parser
stores a fighter's rounds as 2, 4, 6 instead of 1, 2, 3. Until the parser is
fixed, the ETL repairs the labels: each fighter's labels in one fight are sorted
by round number and renumbered 1..N, in the same order. Labels that are already
1..N are left alone, so the step is idempotent.

It only relabels, never adds or drops a round. A fight that is missing a round
keeps one label fewer than its finish round, and validate_etl's round-label
check still reports it.

A fighter's labels are skipped, unchanged, when any of them is NULL or not a
round number, when the fighter is NULL (the early placeholder rows), or when two
rows carry the same number, because no order can be trusted then. The
round-label check reports those too.

A label keeps its form: "Round 4" becomes "Round 2", a bare "4" becomes "2".

Usage (from the repo root):
    python backend/scraper/round_renumbering.py --dry-run   # count, change nothing
    python backend/scraper/round_renumbering.py             # renumber
It also runs in post_scrape_clean.py phase 2, before validation.
"""

import argparse
import logging
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import text

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db.database import engine

log = logging.getLogger(__name__)

_ROUND_RE = re.compile(r"^(Round\s+)?(\d+)$")


@dataclass(frozen=True)
class Relabel:
    row_id: str
    fight_id: str
    fighter: str
    old: str
    new: str


@dataclass
class Plan:
    changes: list            # [Relabel]
    groups_changed: int      # fight-and-fighter groups that get new labels
    groups_skipped: int      # groups left alone because their labels can't be ordered

    @property
    def fights_changed(self) -> int:
        return len({c.fight_id for c in self.changes})


def plan_renumbering(rows) -> Plan:
    """
    rows: iterable of (row_id, fight_id, fighter, round_label) from fight_stats.
    Returns the relabels that make each fighter's labels in a fight 1..N.
    """
    groups = defaultdict(list)
    for row_id, fight_id, fighter, label in rows:
        groups[(fight_id, fighter)].append((row_id, label))

    changes, changed, skipped = [], 0, 0
    for (fight_id, fighter), members in groups.items():
        if fight_id is None or fighter is None:
            skipped += 1
            continue
        parsed = []
        for row_id, label in members:
            m = _ROUND_RE.match(str(label).strip()) if label is not None else None
            if not m:
                break
            parsed.append((int(m.group(2)), bool(m.group(1)), row_id, label))
        else:
            numbers = [p[0] for p in parsed]
            if len(set(numbers)) != len(numbers):
                skipped += 1
                continue
            group = []
            for new_n, (old_n, worded, row_id, label) in enumerate(sorted(parsed), start=1):
                if old_n != new_n:
                    group.append(Relabel(row_id, fight_id, fighter, label,
                                         f"Round {new_n}" if worded else str(new_n)))
            if group:
                changes.extend(group)
                changed += 1
            continue
        skipped += 1
    return Plan(changes, changed, skipped)


def renumber_round_labels(dry_run: bool = False) -> Plan:
    """Renumber fight_stats ROUND labels in the database. Returns the plan applied."""
    with engine.connect() as conn:
        rows = conn.execute(text('SELECT id, fight_id, "FIGHTER", "ROUND" FROM fight_stats')).fetchall()
        plan = plan_renumbering(rows)
        log.info(f"  Round labels: {len(plan.changes):,} rows in {plan.groups_changed:,} fighter-fights "
                 f"({plan.fights_changed:,} fights) to renumber; "
                 f"{plan.groups_skipped:,} fighter-fights skipped (NULL, unreadable or repeated labels)")
        for c in plan.changes[:20]:
            log.info(f"    {c.fight_id} {c.fighter}: {c.old!r} -> {c.new!r}")
        if dry_run or not plan.changes:
            if dry_run:
                log.info("  [DRY RUN] nothing written")
            return plan
        # One transaction. Each update is by row id and only if the label is
        # still the one planned from, so a concurrent change is left alone.
        updated = 0
        for c in plan.changes:
            updated += conn.execute(
                text('UPDATE fight_stats SET "ROUND" = :new WHERE id = :id AND "ROUND" = :old'),
                {"id": c.row_id, "old": c.old, "new": c.new}).rowcount
        conn.commit()
        log.info(f"  Renumbered {updated:,} of {len(plan.changes):,} planned rows")
    return plan


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="count what would change; write nothing")
    renumber_round_labels(dry_run=ap.parse_args().dry_run)
