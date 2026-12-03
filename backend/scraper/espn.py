"""
ESPN's public site API for UFC cards, bouts and athletes.

Replaces UFCStats as the source of upcoming cards. From 2026-11-28 UFCStats
answers scripts with a "Checking your browser" page that only a real browser
passes; ESPN serves the same cards as plain JSON with no such check.

Endpoints (undocumented, but public and unauthenticated):
  scoreboard   site.api.espn.com/.../scoreboard?dates=YYYY  every event in a year, with its bouts
  competition  sports.core.api.espn.com/.../competitions/ID  one bout: title, weight class, card order
  athlete      sports.core.api.espn.com/.../athletes/ID      one fighter: name, date of birth, height, reach

Checked against the database on 2026-12-03:
  - Event date: the start in New York time equals event_details.date_proper
    for all 168 UFC events from 2023 on. UFCStats dates every event by its US
    date, Australian and Asian cards included.
  - Title and interim flags agree with fight_results on all 503 bouts of 2026.
  - Weight classes are our names, except "Catchweight" for "Catch Weight".
"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

import requests

SCOREBOARD = 'https://site.api.espn.com/apis/site/v2/sports/mma/ufc/scoreboard'
CORE = 'https://sports.core.api.espn.com/v2/sports/mma'
# No custom User-Agent: requests' own ("python-requests/x.y") says plainly that
# this is a script. ESPN's CDN refuses agents containing "bot" or "scraper";
# this client does not pick a name to get around that, and never poses as a browser.
HEADERS = {'Accept': 'application/json'}
TIMEOUT = 30
RETRIES = 3

# UFCStats dates every card by its US date; ESPN gives the start in UTC.
US_EASTERN = ZoneInfo('America/New_York')

# Bouts ESPN keeps on a card after they are called off.
DROPPED_STATUSES = ('CANCEL', 'POSTPONE', 'FORFEIT')

# ESPN abbreviates the state in a venue address; our rows spell it out
# ("Las Vegas, Nevada, USA"), as UFCStats did.
REGIONS = {
    'USA': {
        'AL': 'Alabama', 'AK': 'Alaska', 'AZ': 'Arizona', 'AR': 'Arkansas', 'CA': 'California',
        'CO': 'Colorado', 'CT': 'Connecticut', 'DE': 'Delaware', 'DC': 'District of Columbia',
        'FL': 'Florida', 'GA': 'Georgia', 'HI': 'Hawaii', 'ID': 'Idaho', 'IL': 'Illinois',
        'IN': 'Indiana', 'IA': 'Iowa', 'KS': 'Kansas', 'KY': 'Kentucky', 'LA': 'Louisiana',
        'ME': 'Maine', 'MD': 'Maryland', 'MA': 'Massachusetts', 'MI': 'Michigan', 'MN': 'Minnesota',
        'MS': 'Mississippi', 'MO': 'Missouri', 'MT': 'Montana', 'NE': 'Nebraska', 'NV': 'Nevada',
        'NH': 'New Hampshire', 'NJ': 'New Jersey', 'NM': 'New Mexico', 'NY': 'New York',
        'NC': 'North Carolina', 'ND': 'North Dakota', 'OH': 'Ohio', 'OK': 'Oklahoma', 'OR': 'Oregon',
        'PA': 'Pennsylvania', 'RI': 'Rhode Island', 'SC': 'South Carolina', 'SD': 'South Dakota',
        'TN': 'Tennessee', 'TX': 'Texas', 'UT': 'Utah', 'VT': 'Vermont', 'VA': 'Virginia',
        'WA': 'Washington', 'WV': 'West Virginia', 'WI': 'Wisconsin', 'WY': 'Wyoming',
    },
    'Canada': {
        'AB': 'Alberta', 'BC': 'British Columbia', 'MB': 'Manitoba', 'NB': 'New Brunswick',
        'NL': 'Newfoundland and Labrador', 'NS': 'Nova Scotia', 'ON': 'Ontario',
        'PE': 'Prince Edward Island', 'QC': 'Quebec', 'SK': 'Saskatchewan',
    },
    'Australia': {
        'ACT': 'Australian Capital Territory', 'NSW': 'New South Wales', 'NT': 'Northern Territory',
        'QLD': 'Queensland', 'SA': 'South Australia', 'TAS': 'Tasmania', 'VIC': 'Victoria',
        'WA': 'Western Australia',
    },
}


class EspnError(RuntimeError):
    """ESPN did not answer, or answered with something that is not a card."""


@dataclass
class Competitor:
    athlete_id: str
    name: str
    order: int
    winner: bool | None


@dataclass
class Bout:
    id: str
    start: datetime
    status: str          # ESPN status name, e.g. STATUS_SCHEDULED, STATUS_FINAL
    completed: bool
    competitors: list[Competitor]

    @property
    def dropped(self) -> bool:
        return any(s in self.status for s in DROPPED_STATUSES)


@dataclass
class Event:
    id: str
    name: str
    start: datetime
    state: str           # pre, in or post
    location: str
    bouts: list[Bout] = field(default_factory=list)

    @property
    def local_date(self) -> date:
        return self.start.astimezone(US_EASTERN).date()

    @property
    def is_numbered(self) -> bool:
        return bool(re.match(r'^UFC\s+\d+', self.name))


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

def get_json(session: requests.Session, url: str, params: dict | None = None) -> dict:
    """GET a JSON document, retrying transient failures."""
    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            resp = session.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
            if resp.status_code == 404:
                raise EspnError(f'{url}: not found')
            resp.raise_for_status()
            return resp.json()
        except EspnError:
            raise
        except (requests.RequestException, ValueError) as e:
            last = e
            time.sleep(2 ** attempt)
    raise EspnError(f'{url}: {last}')


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def _when(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace('Z', '+00:00'))


def ascii_name(name: str) -> str:
    """Accent-folded, as UFCStats spells names: "Jiří Procházka" -> "Jiri Prochazka"."""
    return ' '.join(unicodedata.normalize('NFKD', name or '').encode('ascii', 'ignore').decode().split())


def event_name(name: str) -> str:
    """Our spelling of an event name: ESPN sometimes drops the period in "vs."."""
    return re.sub(r'\bvs\b\.?', 'vs.', ' '.join((name or '').split()))


def location(venue: dict | None) -> str:
    address = (venue or {}).get('address') or {}
    city, state, country = address.get('city'), address.get('state'), address.get('country')
    state = REGIONS.get(country or '', {}).get(state or '', state)
    return ', '.join(p for p in (city, state, country) if p)


def is_ufc_event(name: str) -> bool:
    """UFC cards only: not the Contender Series, and not TUF's in-show bouts.

    UFCStats records numbered events, Fight Nights and TUF finales, but not
    the Contender Series or the fights inside a TUF season.
    """
    n = (name or '').lower()
    if 'contender series' in n:
        return False
    if 'ultimate fighter' in n and 'finale' not in n:
        return False
    return True


def parse_scoreboard(doc: dict) -> list[Event]:
    events = []
    for ev in doc.get('events') or []:
        bouts = []
        for comp in ev.get('competitions') or []:
            competitors = [
                Competitor(
                    athlete_id=str(c['id']),
                    name=ascii_name((c.get('athlete') or {}).get('displayName') or ''),
                    order=int(c.get('order') or 0),
                    winner=c.get('winner'),
                )
                for c in comp.get('competitors') or []
            ]
            status = (comp.get('status') or {}).get('type') or {}
            bouts.append(Bout(
                id=str(comp['id']),
                start=_when(comp.get('date') or ev['date']),
                status=status.get('name') or '',
                completed=bool(status.get('completed')),
                competitors=sorted(competitors, key=lambda c: c.order),
            ))
        events.append(Event(
            id=str(ev['id']),
            name=event_name(ev.get('name') or ''),
            start=_when(ev['date']),
            state=((ev.get('status') or {}).get('type') or {}).get('state') or '',
            location=location((ev.get('venues') or [None])[0]),
            bouts=bouts,
        ))
    return events


def weight_class(competition: dict) -> str:
    text = ((competition.get('type') or {}).get('text') or '').strip()
    return 'Catch Weight' if text.lower().replace(' ', '') == 'catchweight' else text


def title_flags(competition: dict) -> tuple[bool, bool]:
    """(is_title_fight, is_interim) from a bout's types, e.g. "UFC Interim Lightweight Title"."""
    types = ' '.join((t.get('text') or '') for t in competition.get('types') or []).lower()
    is_title = 'title' in types
    return is_title, is_title and 'interim' in types


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def season(session: requests.Session, year: int) -> list[Event]:
    """Every event ESPN lists for a calendar year, with its bouts."""
    return parse_scoreboard(get_json(session, SCOREBOARD, {'dates': str(year)}))


def competition(session: requests.Session, event_id: str, competition_id: str) -> dict:
    return get_json(session, f'{CORE}/leagues/ufc/events/{event_id}/competitions/{competition_id}')


def athlete(session: requests.Session, athlete_id: str) -> dict:
    return get_json(session, f'{CORE}/athletes/{athlete_id}')


def date_of_birth(athlete_doc: dict) -> date | None:
    dob = athlete_doc.get('dateOfBirth')
    return _when(dob).date() if dob else None
