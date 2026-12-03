"""
Validate the re-scrape of the fights in reports/short_rounds_fights.csv.

Those fights were stored with their first round dropped and later rounds
labelled one too low. This checks the re-scraped rows, read-only:

  rounds    each fighter has exactly rounds 1..finish round, labelled as plain
            numbers, one row each, and both rows carry the fight's two fighter ids
  typed     post_scrape_clean.py has filled the typed columns
  shift     every round in the backup taken before the re-scrape reappears,
            unchanged, one round later (old round k == new round k+1)
  espn      each fighter's round sums equal ESPN's fight totals
            (reports/short_rounds_espn_totals.csv, a snapshot taken 2026-12-03)

A fight fails on any rounds, typed or shift problem. ESPN differences are
listed separately: on 313 intact fights from 2026-05-30 on, ESPN differed on
one fight's strike counts and on control time in 3 fights (by 1 to 11 seconds),
so an isolated small difference may be ESPN's, and each needs a look.
The two Road to UFC 4.6 fights have no ESPN reference; ESPN does not list that event.

Usage (from backend/):
    python scraper/validate_short_rounds.py                     # all 219 fights
    python scraper/validate_short_rounds.py --fight-id 2CR5W0   # one or more fights

Exits 1 if any fight fails or differs from ESPN, 0 otherwise.
Writes reports/short_rounds_validation.json.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from db.database import engine  # noqa: E402

REPORTS = Path(__file__).resolve().parent / 'reports'
FIGHTS_CSV = REPORTS / 'short_rounds_fights.csv'
BACKUP_CSV = REPORTS / 'short_rounds_backup.csv'
ESPN_CSV = REPORTS / 'short_rounds_espn_totals.csv'
REPORT_JSON = REPORTS / 'short_rounds_validation.json'

# Text columns as scraped; a shifted round must match on every one.
RAW = ['KD', 'SIG.STR.', 'SIG.STR. %', 'TOTAL STR.', 'TD', 'TD %', 'SUB.ATT', 'REV.', 'CTRL',
       'HEAD', 'BODY', 'LEG', 'DISTANCE', 'CLINCH', 'GROUND']
# Typed columns the features read, and the ESPN totals they are summed against.
TOTALS = ['kd', 'sig_str_landed', 'sig_str_attempted', 'total_str_landed', 'total_str_attempted',
          'td_landed', 'td_attempted', 'ctrl_seconds']
TYPED = {'kd': 'kd_int'}  # ESPN column -> fight_stats column, where the names differ


# The backup is Postgres COPY CSV with NULL written as backslash-N. Both sides are
# compared as text with NULL as that marker, so NULL and '' stay distinct.
NULL = chr(92) + 'N'


def _text(df):
    return df.astype(object).where(df.notna(), NULL).astype(str)


def load(fight_ids):
    params = {'ids': tuple(fight_ids)}
    stats = pd.read_sql(text('SELECT * FROM fight_stats WHERE fight_id IN :ids'), engine, params=params)
    fights = pd.read_sql(text('''
        SELECT fd.id AS fight_id, fd."BOUT" AS bout, fd.fighter_a_id, fd.fighter_b_id,
               fr."ROUND" AS finish_round
        FROM fight_details fd JOIN fight_results fr ON fr.fight_id = fd.id
        WHERE fd.id IN :ids'''), engine, params=params).set_index('fight_id')
    return stats, fights


def check_fight(fid, fight, rows, backup, espn):
    problems, espn_diffs = [], []
    finish = int(fight.finish_round)
    expected = {str(r) for r in range(1, finish + 1)}
    ids = {fight.fighter_a_id, fight.fighter_b_id}

    # rounds
    if rows.empty:
        return [f'no fight_stats rows (finish round {finish})'], espn_diffs
    labels = set(rows['ROUND'])
    if not labels <= {str(r) for r in range(1, 6)}:
        problems.append(f'round labels {sorted(labels)} are not plain 1-5')
    if len(rows) != 2 * finish:
        problems.append(f'{len(rows)} rows, expected {2 * finish} (2 fighters x {finish} rounds)')
    for fighter, g in rows.groupby('FIGHTER'):
        if set(g['ROUND']) != expected or g['ROUND'].duplicated().any():
            problems.append(f'{fighter}: rounds {sorted(g["ROUND"])}, expected {sorted(expected)}')
    if rows['fighter_id'].isna().any():
        problems.append(f'{int(rows["fighter_id"].isna().sum())} rows have no fighter_id')
    elif set(rows['fighter_id']) != ids:
        problems.append(f'fighter ids {sorted(set(rows["fighter_id"]))} are not the fight\'s {sorted(ids)}')

    # typed
    typed = [TYPED.get(c, c) for c in TOTALS]
    empty = [c for c in typed if rows[c].isna().any()]
    if empty:
        problems.append(f'typed columns not filled: {empty} (has post_scrape_clean.py run?)')

    # shift
    if not backup.empty:
        new = _text(rows.set_index(['FIGHTER', 'ROUND'])[RAW])
        for old in backup.to_dict('records'):
            key = (old['FIGHTER'], str(int(old['ROUND']) + 1))
            if key not in new.index:
                problems.append(f'old round {old["ROUND"]} of {old["FIGHTER"]} has no round {key[1]} to land in')
                continue
            diff = [c for c in RAW if old[c] != new.loc[key, c]]
            if diff:
                problems.append(f'{old["FIGHTER"]}: old round {old["ROUND"]} != new round {key[1]} in {diff}')

    # espn
    if not espn.empty and not empty:
        sums = rows.groupby('fighter_id')[typed].sum()
        for e in espn.itertuples(index=False):
            if e.fighter_id not in sums.index:
                continue  # reported under rounds
            for c in TOTALS:
                ours, theirs = int(sums.loc[e.fighter_id, TYPED.get(c, c)]), getattr(e, c)
                if pd.notna(theirs) and ours != int(theirs):
                    espn_diffs.append(f'{e.our_name} {c}: ours {ours}, ESPN {int(theirs)}')
    return problems, espn_diffs


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--fight-id', nargs='+', help='validate only these fights')
    args = ap.parse_args()

    listed = pd.read_csv(FIGHTS_CSV, dtype=str)
    fight_ids = args.fight_id or list(listed.fight_id)
    unknown = sorted(set(fight_ids) - set(listed.fight_id))
    if unknown:
        sys.exit(f'not in {FIGHTS_CSV.name}: {unknown}')

    backup = pd.read_csv(BACKUP_CSV, dtype=str, keep_default_na=False)  # NULL stays as the marker
    backup = backup[['fight_id', 'FIGHTER', 'ROUND'] + RAW]
    espn = pd.read_csv(ESPN_CSV, dtype={'fight_id': str, 'fighter_id': str})
    stats, fights = load(fight_ids)
    stats['ROUND'] = stats['ROUND'].astype(str)

    results, failed, differs = [], 0, 0
    for fid in fight_ids:
        problems, diffs = check_fight(
            fid, fights.loc[fid], stats[stats.fight_id == fid],
            backup[backup.fight_id == fid], espn[espn.fight_id == fid])
        status = 'FAIL' if problems else ('ESPN-DIFF' if diffs else 'PASS')
        failed += status == 'FAIL'
        differs += status == 'ESPN-DIFF'
        if status != 'PASS':
            print(f'{status:9} {fid} {fights.loc[fid].bout}')
            for p in problems + diffs:
                print(f'          {p}')
        results.append({'fight_id': fid, 'bout': fights.loc[fid].bout, 'status': status,
                        'problems': problems, 'espn_diffs': diffs,
                        'espn_reference': bool((espn.fight_id == fid).any())})

    no_ref = [r['fight_id'] for r in results if not r['espn_reference']]
    passed = len(results) - failed - differs
    print(f'\n{len(results)} fights: {passed} pass, {failed} fail, {differs} differ from ESPN only'
          + (f'; no ESPN reference for {", ".join(no_ref)}' if no_ref else ''))
    REPORT_JSON.write_text(json.dumps({
        'checked_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'fights': len(results), 'pass': passed, 'fail': failed, 'espn_diff': differs,
        'results': results}, indent=2))
    print(f'report: {REPORT_JSON}')
    sys.exit(1 if failed or differs else 0)


if __name__ == '__main__':
    main()
