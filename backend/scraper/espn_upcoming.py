"""
ESPN fallback for the upcoming-card scrape.

run_upcoming.py calls this only when the UFCStats upcoming scrape fails. UFCStats
stays the primary source; this keeps the cards we already list current until it
recovers.

What it does, and why it is narrow:
  - It only touches events already in upcoming_events, matched to ESPN by date.
    It never creates an event: one written here would have no UFCStats URL, and
    the next successful UFCStats run would add the same card again beside it.
    ESPN events we do not list are logged and left for UFCStats.
  - A bout we already store keeps its fighters exactly as UFCStats resolved
    them. The fallback refreshes weight class, title flags and card position.
  - A bout ESPN lists and we do not is added with each matched fighter's stored
    UFCStats URL, in ESPN's corner order. That order agreed with UFCStats' A/B
    order on all 64 bouts both listed on 2026-12-03, so the next UFCStats run
    updates the row instead of deleting it and its prediction.
  - A bout ESPN no longer lists is removed with its prediction, as UFCStats
    does, but never once the fight is frozen (migration 011), and not at all
    when ESPN's card is under half the size of ours.

Fighters are matched at run time on exact name plus date of birth
(espn_identity.py), and nothing is stored about the match. Every fighter on a
card that does not match is logged with ESPN's date of birth and ours.

Usage (from backend/):
    python scraper/espn_upcoming.py --dry-run
"""

from __future__ import annotations

import argparse
import logging
import os
import random
import string
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

import requests
from rapidfuzz import fuzz
from sqlalchemy import text

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, backend_dir)

from scraper import espn
from scraper.espn_identity import FighterIndex, Match, compact

logger = logging.getLogger(__name__)

# ESPN's card under this share of ours looks like a partial reply, not withdrawals.
MIN_CARD_SHARE = 0.5

# Tables whose ids share one namespace, as upcoming_scraper.py treats them.
ID_TABLES = (
    'event_details', 'fighter_details', 'fight_details', 'fight_results', 'fight_stats',
    'fighter_tott', 'upcoming_events', 'upcoming_fights', 'upcoming_predictions',
)


@dataclass
class CardBout:
    """One bout on ESPN's card, with each corner matched to our fighters (or not)."""
    competition_id: str
    position: int                # 0 = main event
    names: tuple[str, str]       # ESPN names, accent-folded, corner order
    matches: tuple[Match, Match]
    weight_class: str
    is_title: bool
    is_interim: bool


@dataclass
class OurFight:
    id: str
    a_id: str | None
    b_id: str | None
    a_name: str
    b_name: str
    espn_competition_id: str | None
    frozen: bool
    has_prediction: bool


@dataclass
class Plan:
    updates: list[tuple[OurFight, CardBout]] = field(default_factory=list)
    inserts: list[CardBout] = field(default_factory=list)
    removals: list[OurFight] = field(default_factory=list)
    kept: list[tuple[OurFight, str]] = field(default_factory=list)   # not on ESPN's card, and why kept


def is_placeholder(name: str) -> bool:
    return not name.strip() or 'tba' in name.lower().split() or name.strip().lower() == 'tbd'


def similar_names(ours: str, theirs: str) -> bool:
    """The same fighter spelled two ways: "Mahammadali Osmanli" / "Mehemmedeli Osmanli",
    "Roman Gabriel Puga" / "Roman Puga". Only used for the opponent of a fighter
    already matched, so a shared surname is enough."""
    a, b = espn.ascii_name(ours).lower().split(), espn.ascii_name(theirs).lower().split()
    if not a or not b:
        return False
    return compact(a[-1]) == compact(b[-1]) or fuzz.token_set_ratio(' '.join(a), ' '.join(b)) >= 85


def _corner(our_id: str | None, our_name: str, m: Match, name: str, loose: bool) -> bool:
    """Is ESPN's corner (m, name) the fighter in our corner (our_id, our_name)?"""
    if m.fighter and our_id:
        return m.fighter.id == our_id
    return similar_names(our_name, name) if loose else compact(our_name) == compact(name)


def same_bout(f: OurFight, bout: CardBout) -> bool:
    """One corner is clearly the same fighter and the other is the same fighter
    or a close spelling. A fighter is on a card once, so a bout that shares a
    fighter but has a different opponent is a changed bout, not this one."""
    (m0, m1), (n0, n1) = bout.matches, bout.names
    for (i0, s0), (i1, s1) in (((f.a_id, f.a_name), (f.b_id, f.b_name)),
                               ((f.b_id, f.b_name), (f.a_id, f.a_name))):
        if ((_corner(i0, s0, m0, n0, False) and _corner(i1, s1, m1, n1, True))
                or (_corner(i0, s0, m0, n0, True) and _corner(i1, s1, m1, n1, False))):
            return True
    return False


def plan_event(ours: list[OurFight], card: list[CardBout]) -> Plan:
    """Pair ESPN's card with our fights, and decide what to update, add and remove.

    A card bout pairs with one of our fights by ESPN competition id, then by
    same_bout(). Our fights left unpaired are off ESPN's card.
    """
    plan = Plan()
    left = list(ours)

    def take(pred) -> OurFight | None:
        for f in left:
            if pred(f):
                left.remove(f)
                return f
        return None

    for bout in card:
        mine = (
            take(lambda f: f.espn_competition_id == bout.competition_id)
            or take(lambda f: same_bout(f, bout))
        )
        if mine:
            plan.updates.append((mine, bout))
        else:
            plan.inserts.append(bout)

    partial = len(card) < MIN_CARD_SHARE * len(ours)
    for f in left:
        if f.frozen:
            plan.kept.append((f, 'frozen: its section has started'))
        elif partial:
            plan.kept.append((f, f'ESPN lists {len(card)} bouts against our {len(ours)}; not trusted for removals'))
        else:
            plan.removals.append(f)
    return plan


# ---------------------------------------------------------------------------
# ESPN
# ---------------------------------------------------------------------------

def _card(session: requests.Session, event: espn.Event, index: FighterIndex, dobs: dict) -> list[CardBout]:
    """ESPN's live card for one event, main event first."""
    rows = []
    for order, bout in enumerate(event.bouts):
        if bout.dropped or len(bout.competitors) != 2:
            continue
        if any(is_placeholder(c.name) for c in bout.competitors):
            continue   # "TBA vs Opponent TBA": a slot, not a bout
        comp = espn.competition(session, event.id, bout.id)
        matches = []
        for c in bout.competitors:
            if c.athlete_id not in dobs:
                dobs[c.athlete_id] = espn.date_of_birth(espn.athlete(session, c.athlete_id))
            matches.append(index.match(c.name, dobs[c.athlete_id]))
        is_title, is_interim = espn.title_flags(comp)
        # matchNumber 1 is the main event. The scoreboard lists bouts main event last.
        rank = comp.get('matchNumber') or 1000 - order
        rows.append((rank, CardBout(
            competition_id=bout.id,
            position=0,
            names=(bout.competitors[0].name, bout.competitors[1].name),
            matches=(matches[0], matches[1]),
            weight_class=espn.weight_class(comp),
            is_title=is_title,
            is_interim=is_interim,
        )))
    rows.sort(key=lambda r: r[0])
    for position, (_, bout) in enumerate(rows):
        bout.position = position
    return [b for _, b in rows]


def _log_unmatched(card: list[CardBout], dobs_by_name: dict, label: str) -> int:
    n = 0
    for bout in card:
        for name, m in zip(bout.names, bout.matches):
            if m.fighter:
                continue
            n += 1
            ours = ', '.join(str(d) if d else 'unknown' for d in m.our_dobs) or 'none'
            logger.warning(
                f'Unmatched fighter {name!r} ({label}): {m.reason}. '
                f'ESPN date of birth {dobs_by_name.get(name) or "unknown"}; '
                f'ours for this name: {ours}'
            )
    return n


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

def _our_events(conn) -> list[dict]:
    return [dict(r) for r in conn.execute(text("""
        SELECT id, event_name, date_proper, espn_event_id
        FROM upcoming_events WHERE date_proper >= CURRENT_DATE
        ORDER BY date_proper
    """)).mappings()]


def _our_fights(conn, event_id: str) -> list[OurFight]:
    rows = conn.execute(text("""
        SELECT uf.id, uf.fighter_a_id, uf.fighter_b_id, uf.fighter_a_name, uf.fighter_b_name,
               uf.espn_competition_id,
               now() >= prediction_freeze_at(uf.section_start_at, ue.date_proper) AS frozen,
               EXISTS (SELECT 1 FROM upcoming_predictions up WHERE up.fight_id = uf.id) AS has_prediction
        FROM upcoming_fights uf JOIN upcoming_events ue ON ue.id = uf.event_id
        WHERE uf.event_id = :eid
    """), {'eid': event_id}).fetchall()
    return [OurFight(r[0], r[1], r[2], r[3] or '', r[4] or '', r[5], bool(r[6]), bool(r[7])) for r in rows]


def _existing_ids(conn) -> set[str]:
    ids: set[str] = set()
    for table in ID_TABLES:
        ids.update(r[0] for r in conn.execute(text(f'SELECT id FROM {table}')))
    return ids


def _new_id(taken: set[str]) -> str:
    chars = string.ascii_uppercase + string.digits
    while True:
        candidate = ''.join(random.choices(chars, k=6))
        if candidate not in taken:
            taken.add(candidate)
            return candidate


def _apply(conn, event_id: str, espn_event_id: str, plan: Plan, taken: set[str]) -> None:
    conn.execute(text('UPDATE upcoming_events SET espn_event_id = :e WHERE id = :id'),
                 {'e': espn_event_id, 'id': event_id})
    for mine, bout in plan.updates:
        conn.execute(text("""
            UPDATE upcoming_fights
            SET espn_competition_id = :cid, weight_class = :wc, is_title_fight = :title,
                is_interim_title = :interim, position = :pos, scraped_at = now()
            WHERE id = :id
        """), {'cid': bout.competition_id, 'wc': bout.weight_class, 'title': bout.is_title,
               'interim': bout.is_interim, 'pos': bout.position, 'id': mine.id})
    for bout in plan.inserts:
        a, b = (m.fighter for m in bout.matches)
        conn.execute(text("""
            INSERT INTO upcoming_fights
                (id, event_id, fighter_a_name, fighter_b_name, fighter_a_id, fighter_b_id,
                 fighter_a_url, fighter_b_url, weight_class, is_title_fight, is_interim_title,
                 position, espn_competition_id)
            VALUES (:id, :eid, :an, :bn, :aid, :bid, :aurl, :burl, :wc, :title, :interim, :pos, :cid)
        """), {
            'id': _new_id(taken), 'eid': event_id,
            'an': a.name if a else bout.names[0], 'bn': b.name if b else bout.names[1],
            'aid': a.id if a else None, 'bid': b.id if b else None,
            'aurl': a.url if a else None, 'burl': b.url if b else None,
            'wc': bout.weight_class, 'title': bout.is_title, 'interim': bout.is_interim,
            'pos': bout.position, 'cid': bout.competition_id,
        })
    for f in plan.removals:
        conn.execute(text('DELETE FROM upcoming_predictions WHERE fight_id = :id'), {'id': f.id})
        conn.execute(text('DELETE FROM upcoming_fights WHERE id = :id'), {'id': f.id})


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

def run(dry_run: bool = False) -> bool:
    from db.database import engine

    print('=' * 60)
    print('ESPN FALLBACK - upcoming cards')
    print(f'Started: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}' + ('  [DRY RUN]' if dry_run else ''))
    print('=' * 60)

    session = requests.Session()
    today = datetime.now(timezone.utc).date()   # the database's CURRENT_DATE is UTC
    try:
        espn_events = [
            e for year in (today.year, today.year + 1) for e in espn.season(session, year)
            if espn.is_ufc_event(e.name) and e.local_date >= today
        ]
    except espn.EspnError as e:
        logger.error(f'ESPN unavailable: {e}')
        return False
    by_date: dict[date, list[espn.Event]] = {}
    for e in espn_events:
        by_date.setdefault(e.local_date, []).append(e)

    with engine.connect() as conn:
        ours = _our_events(conn)
        index = FighterIndex.load(conn)
        taken = _existing_ids(conn) if not dry_run else set()

    if not ours:
        logger.error('No upcoming events stored: the fallback only refreshes cards UFCStats has listed')
        return False

    dobs: dict[str, date | None] = {}
    ok = True
    unmatched = 0
    for ev in ours:
        label = f'{ev["event_name"]} ({ev["date_proper"]})'
        same_day = by_date.pop(ev['date_proper'], [])
        if len(same_day) != 1:
            logger.error(f'{label}: {len(same_day)} ESPN events on this date, need exactly one')
            ok = False
            continue
        espn_event = same_day[0]
        try:
            card = _card(session, espn_event, index, dobs)
        except espn.EspnError as e:
            logger.error(f'{label}: ESPN card unavailable - {e}')
            ok = False
            continue
        names = {}
        for b in espn_event.bouts:
            for c in b.competitors:
                names[c.name] = dobs.get(c.athlete_id)
        unmatched += _log_unmatched(card, names, label)

        with engine.connect() as conn:
            plan = plan_event(_our_fights(conn, ev['id']), card)
            print(f'\n>> {label}  <- ESPN {espn_event.id} "{espn_event.name}"')
            print(f'   {len(plan.updates)} refreshed, {len(plan.inserts)} added, '
                  f'{len(plan.removals)} removed, {len(plan.kept)} kept off ESPN\'s card')
            for bout in plan.inserts:
                marks = ['OK' if m.fighter else '--' for m in bout.matches]
                print(f'   + [{marks[0]}] {bout.names[0]} vs [{marks[1]}] {bout.names[1]}  ({bout.weight_class})')
            for f in plan.removals:
                print(f'   - {f.a_name} vs {f.b_name}' + ('  (prediction removed)' if f.has_prediction else ''))
            for f, why in plan.kept:
                logger.warning(f'{label}: kept {f.a_name} vs {f.b_name}, not on ESPN\'s card - {why}')
            if not dry_run:
                _apply(conn, ev['id'], espn_event.id, plan, taken)
                conn.commit()

    for d, evs in sorted(by_date.items()):
        for e in evs:
            print(f'   ESPN lists {e.name} ({d}), not on our cards: left for UFCStats')

    print(f'\nUnmatched fighters: {unmatched} (each logged above with both dates of birth)')
    print('=' * 60)
    return ok


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    parser = argparse.ArgumentParser(description='ESPN fallback for the upcoming-card scrape')
    parser.add_argument('--dry-run', action='store_true', help='Plan without writing to the database')
    args = parser.parse_args()
    sys.exit(0 if run(dry_run=args.dry_run) else 1)


if __name__ == '__main__':
    main()
