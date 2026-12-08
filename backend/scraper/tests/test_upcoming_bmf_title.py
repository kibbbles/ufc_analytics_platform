"""A BMF bout is not a title fight; a divisional title bout still is."""
from bs4 import BeautifulSoup

from scraper.upcoming_scraper import UpcomingScraper

URL = "http://ufcstats.com/fight-details/x"


def _scraper_with_page(html):
    s = UpcomingScraper.__new__(UpcomingScraper)
    s._get = lambda url, delay=None: BeautifulSoup(html, "html.parser")
    return s


def test_bmf_title_bout_is_not_a_title_fight():
    assert _scraper_with_page("<i>UFC BMF Title Bout</i>")._fight_is_title(URL) == (False, False)


def test_divisional_title_bout_is_still_a_title_fight():
    assert _scraper_with_page("<i>UFC Lightweight Title Bout</i>")._fight_is_title(URL) == (True, False)