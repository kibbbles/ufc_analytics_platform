"""
repair_short_rounds.py - replace the round stats of the fights in short_rounds_fights.csv

Those fights were stored with their first round missing and later rounds labelled
one too low. This module writes the corrected rows. It does not fetch or parse
UFCStats: the caller passes in the per-round stats the fixed parser returns for a
fight page, the same list of dicts live_scraper.store_fight_stats() takes:

    {'round': '1', 'fighter': 'Allen Frye Jr.', 'kd': '0', 'sig_str': '19 of 49', ...}

Before anything is written, every fight's rows must:
  - belong to a fight listed in reports/short_rounds_fights.csv
  - cover exactly two fighters, each with rounds 1 to the recorded finish round, once each
  - name the same two fighters already stored for the fight, or, when it has
    none, the two in its BOUT

Three modes:

    Repair(apply=False)                 dry run (default): the checks only, nothing written
    Repair(apply=True, rehearse=True)   the full write path, then rolled back
    Repair(apply=True)                  real: each fight committed

With apply, each fight is one transaction: lock and count the fight's rows,
delete them, insert the new ones, confirm the count, then commit - or, when
rehearsing, roll back. Any failure rolls that fight back and leaves the others
untouched. A rehearsal logs every fight and the summary as "rolled back".

The typed columns and fighter_id are filled by the ETL, not here. Run
post_scrape_clean.py afterwards, then validate_short_rounds.py.

Use from the re-scrape:

    from scraper.repair_short_rounds import Repair
    repair = Repair(apply=args.apply)
    for fight_id, url in repair.fights():
        repair.fight(fight_id, parse_fight_page(url))    # parse_fight_page is yours
    sys.exit(repair.summary())

Or from a file of already-parsed rows, {fight_id: [round dicts]}:

    python scraper/repair_short_rounds.py --rows parsed.json                     # dry run
    python scraper/repair_short_rounds.py --rows parsed.json --apply --rehearse  # rolled back
    python scraper/repair_short_rounds.py --rows parsed.json --apply
"""

import argparse
import json
import logging
import random
import string
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from db.database import engine  # noqa: E402

log = logging.getLogger('repair_short_rounds')

FIGHTS_CSV = Path(__file__).resolve().parent / 'reports' / 'short_rounds_fights.csv'
ID_TABLES = ('event_details', 'fighter_details', 'fighter_tott', 'fight_details', 'fight_results', 'fight_stats')

# Parser key -> fight_stats column, as in live_scraper.store_fight_stats().
COLUMNS = {
    'kd': 'KD', 'sig_str': 'SIG.STR.', 'sig_str_pct': 'SIG.STR. %', 'total_str': 'TOTAL STR.',
    'td': 'TD', 'td_pct': 'TD %', 'sub_att': 'SUB.ATT', 'rev': 'REV.', 'ctrl': 'CTRL',
    'head': 'HEAD', 'body': 'BODY', 'leg': 'LEG', 'distance': 'DISTANCE', 'clinch': 'CLINCH',
    'ground': 'GROUND',
}
INSERT = text(
    'INSERT INTO fight_stats (id, "EVENT", "BOUT", "ROUND", "FIGHTER", event_id, fight_id, '
    + ', '.join(f'"{c}"' for c in COLUMNS.values()) + ') VALUES (:id, :event, :bout, :round, :fighter, '
    ':event_id, :fight_id, ' + ', '.join(f':{k}' for k in COLUMNS) + ')')


class RepairError(Exception):
    """The parsed rows do not fit the fight; nothing was written for it."""


def check(fight_id, rows, finish_round, stored_fighters, bout):
    """Raise RepairError unless rows are exactly rounds 1..finish_round for the fight's two fighters."""
    if not rows:
        raise RepairError('the parser returned no rows')
    fighters = {}
    for r in rows:
        fighters.setdefault(r.get('fighter') or '', []).append(str(r.get('round')))
    if '' in fighters:
        raise RepairError('a row has no fighter name')
    if len(fighters) != 2:
        raise RepairError(f'{len(fighters)} fighters in the rows: {sorted(fighters)}')
    expected = [str(n) for n in range(1, finish_round + 1)]
    for name, rounds in fighters.items():
        if sorted(rounds, key=int) != expected:
            raise RepairError(f'{name}: rounds {rounds}, expected {expected} (finish round {finish_round})')
    if stored_fighters and set(fighters) != set(stored_fighters):
        raise RepairError(f'fighters {sorted(fighters)} are not the stored {sorted(stored_fighters)}')
    if not stored_fighters and set(fighters) != set(bout.split(' vs. ')):
        raise RepairError(f'fighters {sorted(fighters)} are not the two in BOUT "{bout}"')
    unknown = {k for r in rows for k in r} - set(COLUMNS) - {'round', 'fighter'}
    if unknown:
        raise RepairError(f'unexpected keys in the rows: {sorted(unknown)}')


class Repair:
    def __init__(self, apply=False, rehearse=False):
        if rehearse and not apply:
            raise ValueError('rehearse runs the write path; pass apply=True with it')
        self.apply = apply
        self.rehearse = rehearse
        self.listed = pd.read_csv(FIGHTS_CSV, dtype=str).set_index('fight_id')
        self.done, self.failed = [], []
        with engine.connect() as conn:
            self.ids = {i for t in ID_TABLES for (i,) in conn.execute(text(f'SELECT id FROM {t}'))}

    def fights(self):
        """(fight_id, url) for every listed fight, in the CSV's order."""
        return list(zip(self.listed.index, self.listed.url))

    def _new_id(self):
        while True:
            i = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
            if i not in self.ids:
                self.ids.add(i)
                return i

    def fight(self, fight_id, rows):
        """Check and (with apply) write one fight. Returns True on success."""
        try:
            if fight_id not in self.listed.index:
                raise RepairError('not in short_rounds_fights.csv')
            with engine.connect() as conn:
                f = conn.execute(text('''
                    SELECT fd.event_id, e."EVENT", fd."BOUT", fr."ROUND"
                    FROM fight_details fd JOIN event_details e ON e.id = fd.event_id
                    JOIN fight_results fr ON fr.fight_id = fd.id WHERE fd.id = :f'''), {'f': fight_id}).one()
                stored = conn.execute(text('SELECT "FIGHTER" FROM fight_stats WHERE fight_id = :f FOR UPDATE'),
                                      {'f': fight_id}).scalars().all()
                check(fight_id, rows, int(f.ROUND), set(stored), f.BOUT)
                plan = f'{len(stored)} rows -> {len(rows)} rows ({int(f.ROUND)} rounds)'
                if not self.apply:
                    log.info('DRY RUN %s %s: would replace %s', fight_id, f.BOUT, plan)
                    self.done.append(fight_id)
                    return True
                deleted = conn.execute(text('DELETE FROM fight_stats WHERE fight_id = :f'), {'f': fight_id}).rowcount
                if deleted != len(stored):
                    raise RepairError(f'deleted {deleted} rows, counted {len(stored)}')
                for r in rows:
                    conn.execute(INSERT, {
                        'id': self._new_id(), 'event': f.EVENT, 'bout': f.BOUT, 'round': str(r['round']),
                        'fighter': r['fighter'], 'event_id': f.event_id, 'fight_id': fight_id,
                        **{k: r.get(k, '') for k in COLUMNS}})
                now = conn.execute(text('SELECT count(*) FROM fight_stats WHERE fight_id = :f'), {'f': fight_id}).scalar()
                if now != len(rows):
                    raise RepairError(f'{now} rows after insert, expected {len(rows)}')
                if self.rehearse:
                    conn.rollback()
                    log.info('REHEARSED %s %s: %s, rolled back', fight_id, f.BOUT, plan)
                else:
                    conn.commit()
                    log.info('REPAIRED %s %s: %s', fight_id, f.BOUT, plan)
                self.done.append(fight_id)
                return True
        except Exception as e:  # the connection context rolls back whatever this fight wrote
            log.error('SKIPPED %s: %s', fight_id, e)
            self.failed.append((fight_id, str(e)))
            return False

    def summary(self):
        """Log the outcome; return the exit code (1 if any fight failed)."""
        verb = ('rehearsed and rolled back - nothing written' if self.rehearse
                else 'repaired' if self.apply else 'would repair (dry run)')
        log.info('%d %s, %d skipped', len(self.done), verb, len(self.failed))
        for fid, why in self.failed:
            log.info('  skipped %s: %s', fid, why)
        if self.done and self.apply and not self.rehearse:
            log.info('next: python scraper/post_scrape_clean.py, then python scraper/validate_short_rounds.py')
        return 1 if self.failed else 0


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s  %(message)s', datefmt='%H:%M:%S')
    ap = argparse.ArgumentParser(description='Replace round stats for listed fights from parsed rows.')
    ap.add_argument('--rows', required=True, help='JSON file: {fight_id: [round dicts]}')
    ap.add_argument('--apply', action='store_true', help='write to the database (default: dry run)')
    ap.add_argument('--rehearse', action='store_true', help='with --apply: run every write, then roll back')
    args = ap.parse_args()
    if args.rehearse and not args.apply:
        ap.error('--rehearse needs --apply')
    repair = Repair(apply=args.apply, rehearse=args.rehearse)
    for fight_id, rows in json.loads(Path(args.rows).read_text(encoding='utf-8')).items():
        repair.fight(fight_id, rows)
    sys.exit(repair.summary())


if __name__ == '__main__':
    main()
