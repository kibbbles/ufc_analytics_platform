"""
fetch_short_rounds.py - fetch the round stats of every fight in short_rounds_fights.csv

Read-only: it fetches each fight page with live_scraper's browser and parses it
with live_scraper.scrape_fight_detail_stats(), the fixed parser, and writes the
rows to reports/short_rounds_parsed.json as {fight_id: [round dicts]}. Nothing
is written to the database; repair_short_rounds.py --rows does that.

It saves after every fight and skips fights already in the file, so a stopped
run resumes where it left off.

The parser labels these pages' rounds 2, 4, 6: each round's data follows a
header-only tbody ("Round N") that it also counts. round_renumbering.py repairs
that in the ETL, but repair_short_rounds.py checks the labels before the ETL
runs, so the same relabeling is applied here, and only to that exact pattern:
a fighter whose labels are 2, 4, .., 2N becomes 1..N, in order. Anything else is
left as parsed, and the repair's check rejects it.

Usage (from backend/):
    python scraper/fetch_short_rounds.py
"""

import json
import logging
import sys
from pathlib import Path

import pandas as pd


REPORTS = Path(__file__).resolve().parent / 'reports'
FIGHTS_CSV = REPORTS / 'short_rounds_fights.csv'
OUT = REPORTS / 'short_rounds_parsed.json'

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
log = logging.getLogger('fetch_short_rounds')


def relabel(rows):
    """Map a fighter's round labels 2, 4, .., 2N to 1..N; leave any other pattern alone."""
    by_fighter = {}
    for r in rows:
        by_fighter.setdefault(r.get('fighter'), []).append(r)
    for fighter_rows in by_fighter.values():
        labels = [str(r.get('round')) for r in fighter_rows]
        if labels == [str(2 * k) for k in range(1, len(labels) + 1)]:
            for r in fighter_rows:
                r['round'] = str(int(r['round']) // 2)
    return rows


def save(parsed):
    OUT.write_text(json.dumps({f: relabel(rows) for f, rows in parsed.items()}, indent=1, sort_keys=True),
                   encoding='utf-8')


def main() -> int:
    fights = pd.read_csv(FIGHTS_CSV, dtype=str)
    parsed = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    todo = fights[~fights.fight_id.isin(parsed)]
    log.info('%d fights listed, %d already fetched, %d to fetch', len(fights), len(parsed), len(todo))

    # Imported here so the module's relabel() can be tested without a browser.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from live_scraper import LiveUFCScraper

    scraper = LiveUFCScraper()
    empty = []
    try:
        for i, f in enumerate(todo.itertuples(), 1):
            rows = scraper.scrape_fight_detail_stats(f.url)['round_stats']
            if not rows:
                empty.append(f.fight_id)
                log.warning('%d/%d %s: no rows parsed from %s', i, len(todo), f.fight_id, f.url)
                continue
            parsed[f.fight_id] = rows
            save(parsed)
            log.info('%d/%d %s: %d rows', i, len(todo), f.fight_id, len(rows))
    finally:
        scraper._close()
    save(parsed)

    log.info('fetched %d of %d fights; %d returned no rows: %s', len(parsed), len(fights), len(empty), empty)
    return 1 if len(parsed) < len(fights) else 0


if __name__ == '__main__':
    sys.exit(main())
