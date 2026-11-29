"""
ufcstats_links.py - UFCStats links in the form the database stores them.

Between the Nov 22 and Nov 28 2026 scrapes, UFCStats moved to
https://www.ufcstats.com and began serving relative links
("/event-details/...") instead of absolute ones. It also dropped the
data-link attribute and the js-fight-details-click class from fight rows.

Every URL in the database, and every identity key built on one
(fighter_details."URL", event_details."URL", upcoming_events.ufcstats_url,
fight_details.fighter_a_url), is "http://ufcstats.com/<path>". Links are
normalised to that form as they are read, so old and new pages produce the
same keys, and the old host still redirects for navigation.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

BASE = "http://ufcstats.com"
_HOSTS = {"ufcstats.com", "www.ufcstats.com"}

# Clickable fight rows on an event page. Before the change the class list was
# "b-fight-details__table-row b-fight-details__table-row__hover
# js-fight-details-click"; after it, "... row-clickable". The hover class is in both.
FIGHT_ROW_CLASS = re.compile(r"\bb-fight-details__table-row__hover\b")


def canonical(href: str | None) -> str:
    """'http://ufcstats.com/<path>' for any UFCStats link, relative or absolute.

    Empty input gives ''. A link to another site is returned unchanged.
    """
    if not href:
        return ""
    href = href.strip()
    parts = urlsplit(href)
    if parts.netloc and parts.netloc.lower() not in _HOSTS:
        return href
    path = parts.path if parts.path.startswith("/") else "/" + parts.path
    return BASE + path + (f"?{parts.query}" if parts.query else "")


def fight_url(row) -> str:
    """The fight-details URL of an event-page fight row, old or new markup.

    Old rows carried it in data-link; new rows only have an <a> to it.
    Upcoming fights have neither, which gives ''.
    """
    link = row.get("data-link")
    if not link:
        a = row.find("a", href=re.compile(r"/fight-details/"))
        link = a.get("href") if a else ""
    return canonical(link)
