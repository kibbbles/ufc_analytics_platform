"""
Upcoming UFC event scraper — Task 12

Scrapes http://ufcstats.com/statistics/events/upcoming to get all booked
UFC events, then visits each event detail page to get the full fight card
(fighter names, URLs, weight class, title fight flag).

Fighters are matched to fighter_details by URL (primary) with rapidfuzz
name fallback (threshold 88). Unmatched fighters stored with NULL id.

Writes to: upcoming_events, upcoming_fights
Predictions (upcoming_predictions) are computed separately — Task 13.

Usage:
    cd backend && python scraper/upcoming_scraper.py
    cd backend && python scraper/upcoming_scraper.py --dry-run
"""

import sys
import os
import re
import string
import random
import logging
import time
import argparse
from datetime import datetime

from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
import pandas as pd
from sqlalchemy import text

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, backend_dir)

from db.database import engine
from scraper.ufcstats_links import FIGHT_ROW_CLASS, canonical, fight_url as row_fight_url

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('upcoming_scraper.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

UPCOMING_URL = 'http://ufcstats.com/statistics/events/upcoming?page=all'
HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/125.0.0.0 Safari/537.36'
    ),
    'Accept': (
        'text/html,application/xhtml+xml,application/xml;q=0.9,'
        'image/avif,image/webp,image/apng,*/*;q=0.8,'
        'application/signed-exchange;v=b3;q=0.7'
    ),
    'Accept-Language': 'en-US,en;q=0.9',
    'Accept-Encoding': 'gzip, deflate, br',
    'Connection': 'keep-alive',
    'Upgrade-Insecure-Requests': '1',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none',
    'Sec-Fetch-User': '?1',
    'Cache-Control': 'max-age=0',
}
FUZZY_THRESHOLD = 88

# Days a past-dated, unarchived prediction is kept for the archive to reach.
PURGE_GRACE_DAYS = 30


# ---------------------------------------------------------------------------
# Scraper
# ---------------------------------------------------------------------------

class UpcomingScraper:

    def __init__(self):
        self._pw_manager = sync_playwright()
        self._pw = self._pw_manager.__enter__()
        self._browser = self._pw.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        self._context = self._browser.new_context(
            user_agent=HEADERS['User-Agent'],
            viewport={'width': 1920, 'height': 1080},
            locale='en-US',
        )
        # Remove the navigator.webdriver flag that marks headless Chrome as a bot
        self._context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        self._page = self._context.new_page()
        self.existing_ids: set = set()
        self._load_existing_ids()

    # ------------------------------------------------------------------
    # ID generation
    # ------------------------------------------------------------------

    def _load_existing_ids(self):
        tables = [
            'event_details', 'fighter_details', 'fight_details',
            'fight_results', 'fight_stats', 'fighter_tott',
            'upcoming_events', 'upcoming_fights', 'upcoming_predictions',
        ]
        with engine.connect() as conn:
            for table in tables:
                try:
                    for row in conn.execute(text(f'SELECT id FROM {table}')):
                        self.existing_ids.add(row[0])
                except Exception:
                    continue
        logger.info(f'Loaded {len(self.existing_ids)} existing IDs')

    def _new_id(self) -> str:
        chars = string.ascii_uppercase + string.digits
        while True:
            candidate = ''.join(random.choices(chars, k=6))
            if candidate not in self.existing_ids:
                self.existing_ids.add(candidate)
                return candidate

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------

    def _get(self, url: str, delay: tuple = (1.5, 3.0)) -> BeautifulSoup:
        time.sleep(random.uniform(*delay))
        # networkidle waits for the JS challenge to execute and the real page to load
        self._page.goto(url, wait_until='networkidle', timeout=60_000)
        return BeautifulSoup(self._page.content(), 'html.parser')

    def _close(self):
        try:
            self._browser.close()
            self._pw_manager.__exit__(None, None, None)
        except Exception:
            pass

    def _fight_is_title(self, fight_url: str) -> tuple[bool, bool, bool]:
        """Fetch the fight-details page and check for title-fight text.

        UFCStats event-detail rows only show a belt icon (not text) for
        upcoming title fights, so row_text detection misses them. The
        individual fight-details page always contains the full label,
        e.g. "UFC Light Heavyweight Title Bout" or "UFC Interim …".

        Returns (is_title_fight, is_interim, is_bmf). A BMF bout ("UFC BMF
        Title Bout") is not a title fight, but is marked BMF.
        """
        if not fight_url:
            return False, False, False
        try:
            soup = self._get(fight_url, delay=(1.0, 2.0))
            page_text = soup.get_text(separator=' ', strip=True).lower()
            is_title = any(kw in page_text for kw in [
                'title bout', 'championship bout', 'title fight',
                'for the ufc', 'ufc title',
            ]) and 'bmf' not in page_text
            is_interim = is_title and 'interim' in page_text
            return is_title, is_interim, 'bmf' in page_text
        except Exception as e:
            logger.warning(f'Could not fetch fight-details page {fight_url}: {e}')
            return False, False, False

    # ------------------------------------------------------------------
    # Fighter matching
    # ------------------------------------------------------------------

    def _match_by_url(self, url: str) -> str | None:
        """Exact URL lookup against fighter_details."URL"."""
        if not url:
            return None
        with engine.connect() as conn:
            row = conn.execute(
                text('SELECT id FROM fighter_details WHERE "URL" = :url'),
                {'url': url}
            ).fetchone()
        return row[0] if row else None

    def _match_by_name(self, name: str) -> str | None:
        """rapidfuzz WRatio fallback (threshold 88)."""
        try:
            from rapidfuzz import fuzz
        except ImportError:
            logger.warning('rapidfuzz not installed — skipping name fallback')
            return None
        with engine.connect() as conn:
            rows = conn.execute(
                text('SELECT id, "FIRST", "LAST" FROM fighter_details')
            ).fetchall()
        name_q = name.lower().strip()
        best_score, best_id = 0, None
        for row in rows:
            candidate = f"{row[1] or ''} {row[2] or ''}".lower().strip()
            score = fuzz.WRatio(name_q, candidate)
            if score > best_score:
                best_score, best_id = score, row[0]
        if best_score >= FUZZY_THRESHOLD:
            logger.debug(f'Name match: "{name}" → {best_id} (score {best_score})')
            return best_id
        logger.warning(f'No match for "{name}" (best score: {best_score})')
        return None

    def resolve_fighter(self, url: str, name: str) -> str | None:
        """URL when the card gives one, name only when it does not.

        Every fighter_details row stores its UFCStats URL, so a URL with no
        match means the fighter is not in the database yet (usually a debut),
        not that the name should decide. Falling back to the name there picked
        a different person who shares it: UFC 332's Anthony Romero
        (4419acb8...) was predicted with the features of an unrelated Anthony
        Romero (6f813990...).
        """
        if url:
            return self._match_by_url(url)
        return self._match_by_name(name)

    # ------------------------------------------------------------------
    # Scraping — events listing
    # ------------------------------------------------------------------

    def scrape_upcoming_events(self) -> list[dict]:
        """
        Scrape upcoming events listing page.
        Same HTML structure as /completed — mirrors live_scraper.scrape_events_page.
        Returns list of dicts: event_name, ufcstats_url, date_proper, location, is_numbered.
        """
        logger.info(f'Fetching upcoming events: {UPCOMING_URL}')
        soup = self._get(UPCOMING_URL, delay=(0.5, 1.5))
        events = []

        # Verify the UFCStats page rendered correctly before concluding there are no events.
        # All UFCStats statistics pages have b-statistics* class elements (table, header,
        # inner wrapper) even when the data table is empty. If these are absent the page
        # returned a rate-limit/CAPTCHA/error response — raise so the pipeline fails loudly
        # instead of silently leaving the DB stale.
        if not soup.find(class_=re.compile(r'b-statistics')):
            page_title = soup.find('title')
            page_preview = soup.get_text(separator=' ', strip=True)[:300]
            logger.error(
                f'Page title: "{page_title.text if page_title else "none"}" | '
                f'Preview: {page_preview!r}'
            )
            raise RuntimeError(
                'UFCStats upcoming page missing expected b-statistics elements — '
                'possible rate-limit, CAPTCHA, or outage. '
                'Aborting to preserve existing DB data.'
            )

        tbody = soup.find('tbody')
        if not tbody:
            logger.warning('No upcoming events on UFCStats (page loaded but tbody absent)')
            return events

        for row in tbody.find_all('tr', class_='b-statistics__table-row'):
            try:
                link = row.find('a', class_='b-link b-link_style_black')
                if not link:
                    continue
                event_name   = link.text.strip()
                event_url    = canonical(link.get('href'))
                if not event_url:
                    continue

                date_span  = row.find('span', class_='b-statistics__date')
                date_text  = date_span.text.strip() if date_span else ''

                location_td = row.find(
                    'td',
                    class_='b-statistics__table-col b-statistics__table-col_style_big-top-padding'
                )
                location = location_td.text.strip() if location_td else ''

                date_proper = None
                if date_text:
                    try:
                        date_proper = pd.to_datetime(date_text).date()
                    except Exception:
                        pass

                # e.g. "UFC 315" → numbered; "UFC Fight Night: ..." → not numbered
                is_numbered = bool(re.match(r'^UFC\s+\d+', event_name))

                events.append({
                    'event_name':   event_name,
                    'ufcstats_url': event_url,
                    'date_proper':  date_proper,
                    'location':     location,
                    'is_numbered':  is_numbered,
                })
            except Exception as e:
                logger.warning(f'Error parsing event row: {e}')

        logger.info(f'Found {len(events)} upcoming events')
        return events

    # ------------------------------------------------------------------
    # Scraping — fight card per event
    # ------------------------------------------------------------------

    def scrape_event_fights(self, event_url: str) -> list[dict]:
        """
        Scrape the full fight card from an event detail page.

        UFCStats event detail table structure (both upcoming and completed):
          col 0: outcome flag / empty
          col 1: fighter names — two <p><a> per cell (fighter A, fighter B)
          col 2: KD
          col 3: Sig. Str.
          col 4: Sig. Str. %
          col 5: Total Str.
          col 6: Td
          col 7: Td %
          col 8: Sub. Att
          col 9: Pass (or Rev.)
          col 10: weight class text (e.g. "Welterweight", "UFC Lightweight Championship")

        Fighter URLs from cell[1] links — primary key for fighter matching.
        Weight class from cell[10], or the rightmost non-empty text cell.
        Title fight: weight class contains "championship" or "title".

        Returns list of fight dicts.
        """
        logger.info(f'Scraping fight card: {event_url}')
        soup = self._get(event_url)
        fights = []

        # Fight rows — upcoming events use same selector as completed
        rows = soup.find_all('tr', class_=FIGHT_ROW_CLASS)
        if not rows:
            # Upcoming events may use a slightly different class — try broader match
            rows = [
                r for r in soup.find_all('tr', class_=re.compile(r'b-fight-details__table-row'))
                if r.find('td')
            ]

        for row in rows:
            try:
                cells = row.find_all('td', class_='b-fight-details__table-col')
                if not cells:
                    cells = row.find_all('td')
                if len(cells) < 2:
                    continue

                # Fighter names + URLs — cell[1]: two <p> tags, each wrapping an <a>
                fighter_cell = cells[1]
                f_links = fighter_cell.find_all('a')
                if len(f_links) < 2:
                    continue

                fighter_a_name = f_links[0].text.strip()
                fighter_a_url  = canonical(f_links[0].get('href'))
                fighter_b_name = f_links[1].text.strip()
                fighter_b_url  = canonical(f_links[1].get('href'))

                if not fighter_a_name or not fighter_b_name:
                    continue

                # fight detail URL (data-link, or the row's link since Nov 2026) - may be empty for upcoming fights
                fight_url = row_fight_url(row)

                # Title fight detection — scan full row text first (works for
                # completed events). For upcoming fights, UFCStats only shows a
                # belt icon in the row; fall back to fetching the fight-details
                # page which always has the full label as text.
                row_text       = row.get_text(separator=' ', strip=True).lower()
                is_title_fight = any(kw in row_text for kw in [
                    'championship', 'title bout', 'title fight', 'title match',
                    'for the ufc', 'ufc title', 'world title',
                ]) and 'bmf' not in row_text
                is_interim = is_title_fight and 'interim' in row_text
                is_bmf = 'bmf' in row_text
                if not is_title_fight and fight_url:
                    is_title_fight, is_interim, page_bmf = self._fight_is_title(fight_url)
                    is_bmf = is_bmf or page_bmf

                # Weight class — scan cells for weight class keywords
                # Strip title/interim/ufc prefixes to get clean weight class name
                weight_class = ''
                for idx in [6, 7, 8, 9, 10, len(cells) - 1]:
                    if idx < len(cells):
                        raw = cells[idx].get_text(separator=' ', strip=True)
                        if raw and any(
                            kw in raw.lower()
                            for kw in ['weight', 'championship', 'title', 'pound', 'catch', 'women']
                        ):
                            # Normalize: strip "UFC", "Interim", "Championship", "Title Bout",
                            # and "BMF", which the BMF badge shows instead
                            cleaned = re.sub(
                                r'\b(UFC|Interim|Championship|BMF|Title\s+Bout|Title)\b',
                                '', raw, flags=re.IGNORECASE
                            )
                            weight_class = ' '.join(cleaned.split())
                            break

                fights.append({
                    'fighter_a_name':  fighter_a_name,
                    'fighter_a_url':   fighter_a_url,
                    'fighter_b_name':  fighter_b_name,
                    'fighter_b_url':   fighter_b_url,
                    'weight_class':    weight_class,
                    'is_title_fight':  is_title_fight,
                    'is_interim_title': is_interim,
                    'is_bmf':          is_bmf,
                    'ufcstats_url':    fight_url,
                })

            except Exception as e:
                logger.warning(f'Error parsing fight row: {e}')

        logger.info(f'Found {len(fights)} fights for {event_url}')
        return fights

    # ------------------------------------------------------------------
    # DB writes (idempotent upserts)
    # ------------------------------------------------------------------

    def _upsert_event(self, conn, event: dict) -> str:
        """
        Upsert upcoming_event row by ufcstats_url.
        Returns the row's id (existing or newly inserted).
        """
        row = conn.execute(
            text('SELECT id FROM upcoming_events WHERE ufcstats_url = :url'),
            {'url': event['ufcstats_url']}
        ).fetchone()

        if row:
            # Update mutable fields in case date/location changed
            conn.execute(text("""
                UPDATE upcoming_events
                SET event_name  = :name,
                    date_proper = :date,
                    location    = :loc,
                    is_numbered = :numbered,
                    scraped_at  = now()
                WHERE ufcstats_url = :url
            """), {
                'name':     event['event_name'],
                'date':     str(event['date_proper']) if event['date_proper'] else None,
                'loc':      event['location'],
                'numbered': event['is_numbered'],
                'url':      event['ufcstats_url'],
            })
            return row[0]

        event_id = self._new_id()
        conn.execute(text("""
            INSERT INTO upcoming_events
                (id, event_name, date_proper, location, ufcstats_url, is_numbered)
            VALUES
                (:id, :name, :date, :loc, :url, :numbered)
        """), {
            'id':       event_id,
            'name':     event['event_name'],
            'date':     str(event['date_proper']) if event['date_proper'] else None,
            'loc':      event['location'],
            'url':      event['ufcstats_url'],
            'numbered': event['is_numbered'],
        })
        logger.info(f'Inserted event: {event["event_name"]} ({event_id})')
        return event_id

    def _upsert_fight(self, conn, event_id: str, fight: dict, position: int = 0) -> str | None:
        """
        Upsert upcoming_fight row by (event_id, fighter_a_url, fighter_b_url).
        Returns the row's id.
        """
        row = conn.execute(text("""
            SELECT id FROM upcoming_fights
            WHERE event_id = :eid
              AND fighter_a_url = :url_a
              AND fighter_b_url = :url_b
        """), {
            'eid':   event_id,
            'url_a': fight['fighter_a_url'],
            'url_b': fight['fighter_b_url'],
        }).fetchone()

        if row:
            conn.execute(text("""
                UPDATE upcoming_fights
                SET weight_class    = :wc,
                    is_title_fight  = :title,
                    is_interim_title = :interim,
                    is_bmf          = :bmf,
                    fighter_a_id    = :fa_id,
                    fighter_b_id    = :fb_id,
                    ufcstats_url    = :url,
                    position        = :pos,
                    scraped_at      = now()
                WHERE id = :id
            """), {
                'wc':      fight['weight_class'],
                'title':   fight['is_title_fight'],
                'interim': fight.get('is_interim_title', False),
                'bmf':     fight.get('is_bmf', False),
                'fa_id':   fight.get('fighter_a_id'),
                'fb_id':   fight.get('fighter_b_id'),
                'url':     fight['ufcstats_url'],
                'pos':     position,
                'id':      row[0],
            })
            return row[0]

        fight_id = self._new_id()
        conn.execute(text("""
            INSERT INTO upcoming_fights
                (id, event_id, fighter_a_name, fighter_b_name,
                 fighter_a_id, fighter_b_id,
                 fighter_a_url, fighter_b_url,
                 weight_class, is_title_fight, is_interim_title, is_bmf, ufcstats_url, position)
            VALUES
                (:id, :eid, :fa_name, :fb_name,
                 :fa_id, :fb_id,
                 :fa_url, :fb_url,
                 :wc, :title, :interim, :bmf, :url, :pos)
        """), {
            'id':      fight_id,
            'eid':     event_id,
            'fa_name': fight['fighter_a_name'],
            'fb_name': fight['fighter_b_name'],
            'fa_id':   fight.get('fighter_a_id'),
            'fb_id':   fight.get('fighter_b_id'),
            'fa_url':  fight['fighter_a_url'],
            'fb_url':  fight['fighter_b_url'],
            'wc':      fight['weight_class'],
            'title':   fight['is_title_fight'],
            'interim': fight.get('is_interim_title', False),
            'bmf':     fight.get('is_bmf', False),
            'url':     fight['ufcstats_url'],
            'pos':     position,
        })
        logger.info(f'  Fight: {fight["fighter_a_name"]} vs {fight["fighter_b_name"]} ({fight_id})')
        return fight_id

    # ------------------------------------------------------------------
    # Main run
    # ------------------------------------------------------------------

    def _purge_past_events(self, conn) -> None:
        """Remove past-dated cards, but never a prediction nothing has archived.

        upcoming_predictions is the only copy of a pre-fight prediction until
        archive_completed_predictions.py freezes it into past_predictions. The
        purge used to drop every past-dated row, so when the Post-Scrape ETL
        failed on 2026-09-27 and the archive was skipped, the next Saturday's
        run deleted the whole Sep 26 card for good.

        A past fight is now removed once it is archived or never had a
        prediction. An unarchived prediction is kept for PURGE_GRACE_DAYS so
        a later archive run can still reach it; past that it is one the
        archive cannot match (a bout cancelled on the night, or fighter IDs
        that disagree with the result) and is dropped with a warning.
        """
        past = """
            SELECT uf.id FROM upcoming_fights uf
            JOIN upcoming_events ue ON ue.id = uf.event_id
            WHERE ue.date_proper < CURRENT_DATE
        """
        expired = conn.execute(text(f"""
            SELECT uf.fighter_a_name, uf.fighter_b_name, ue.event_name
            FROM upcoming_fights uf
            JOIN upcoming_events ue ON ue.id = uf.event_id
            JOIN upcoming_predictions up ON up.fight_id = uf.id
            WHERE ue.date_proper < CURRENT_DATE - :grace
              AND uf.archived IS NOT TRUE
        """), {'grace': PURGE_GRACE_DAYS}).fetchall()
        for a, b, event in expired:
            logger.warning(f'Dropping unarchived prediction after {PURGE_GRACE_DAYS} days: {a} vs {b} ({event})')

        preds = conn.execute(text(f"""
            DELETE FROM upcoming_predictions
            WHERE fight_id IN (
                {past}
                  AND (uf.archived IS TRUE OR ue.date_proper < CURRENT_DATE - :grace)
            )
        """), {'grace': PURGE_GRACE_DAYS}).rowcount
        fights = conn.execute(text(f"""
            DELETE FROM upcoming_fights uf
            WHERE uf.id IN ({past})
              AND NOT EXISTS (SELECT 1 FROM upcoming_predictions up WHERE up.fight_id = uf.id)
        """)).rowcount
        events = conn.execute(text("""
            DELETE FROM upcoming_events ue
            WHERE ue.date_proper < CURRENT_DATE
              AND NOT EXISTS (SELECT 1 FROM upcoming_fights uf WHERE uf.event_id = ue.id)
        """)).rowcount
        kept = conn.execute(text(f"""
            SELECT COUNT(*) FROM upcoming_predictions WHERE fight_id IN ({past})
        """)).scalar()

        if events or fights or preds:
            print(f'Purged {events} past event(s), {fights} fight(s), {preds} prediction(s)')
        if kept:
            logger.warning(f'Kept {kept} past prediction(s) that are not archived yet')

    def run(self, dry_run: bool = False) -> bool:
        print('=' * 60)
        print('UFC UPCOMING SCRAPER')
        print(f'Started: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
        if dry_run:
            print('[DRY RUN — no DB writes]')
        print('=' * 60)

        try:
            if not dry_run:
                with engine.connect() as conn:
                    self._purge_past_events(conn)
                    conn.commit()

            events = self.scrape_upcoming_events()
            if not events:
                print('No upcoming events found.')
                return True

            total_fights = 0

            for event in events:
                print(f'\n>> {event["event_name"]}  |  {event["date_proper"]}  |  {event["location"]}')

                fights = self.scrape_event_fights(event['ufcstats_url'])

                # Resolve fighter IDs
                for fight in fights:
                    fight['fighter_a_id'] = self.resolve_fighter(
                        fight['fighter_a_url'], fight['fighter_a_name']
                    )
                    fight['fighter_b_id'] = self.resolve_fighter(
                        fight['fighter_b_url'], fight['fighter_b_name']
                    )
                    matched_a = 'OK' if fight['fighter_a_id'] else '--'
                    matched_b = 'OK' if fight['fighter_b_id'] else '--'
                    print(
                        f'  [{matched_a}] {fight["fighter_a_name"]} vs '
                        f'[{matched_b}] {fight["fighter_b_name"]}'
                        + (f'  ({fight["weight_class"]})' if fight['weight_class'] else '')
                        + (' [INTERIM TITLE]' if fight.get('is_interim_title') else ' [TITLE]' if fight['is_title_fight'] else '')
                    )

                if dry_run:
                    total_fights += len(fights)
                    continue

                with engine.connect() as conn:
                    event_id = self._upsert_event(conn, event)
                    live_fight_ids = []
                    for position, fight in enumerate(fights):
                        fid = self._upsert_fight(conn, event_id, fight, position)
                        live_fight_ids.append(fid)

                    # Remove fights that were pulled from the card since last scrape
                    if live_fight_ids:
                        placeholders = ','.join(f"'{fid}'" for fid in live_fight_ids)
                        removed = conn.execute(text(f"""
                            DELETE FROM upcoming_predictions
                            WHERE fight_id IN (
                                SELECT id FROM upcoming_fights
                                WHERE event_id = :eid
                                  AND id NOT IN ({placeholders})
                            )
                        """), {'eid': event_id})
                        stale = conn.execute(text(f"""
                            DELETE FROM upcoming_fights
                            WHERE event_id = :eid
                              AND id NOT IN ({placeholders})
                        """), {'eid': event_id})
                        if stale.rowcount:
                            print(f'  Removed {stale.rowcount} stale fight(s) no longer on the card')

                    conn.commit()

                total_fights += len(fights)

            print('\n' + '=' * 60)
            print(f'Done — {len(events)} events, {total_fights} fights')
            if dry_run:
                print('[DRY RUN — nothing written to DB]')
            print(f'Finished: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
            print('=' * 60)
            return True

        except Exception as e:
            logger.error(f'Scraper failed: {e}', exc_info=True)
            print(f'\nERROR: {e}')
            return False
        finally:
            self._close()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description='Scrape upcoming UFC events into DB')
    parser.add_argument('--dry-run', action='store_true',
                        help='Print scraped data without writing to DB')
    args = parser.parse_args()

    scraper = UpcomingScraper()
    success = scraper.run(dry_run=args.dry_run)
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
