"""Links from UFCStats pages before and after its Nov 2026 change."""

from bs4 import BeautifulSoup

from scraper.ufcstats_links import FIGHT_ROW_CLASS, canonical, fight_url


def test_every_form_of_a_link_gives_the_stored_url():
    stored = "http://ufcstats.com/fighter-details/1338e2c7480bdf9e"
    for href in (
        stored,                                                       # before the change
        "/fighter-details/1338e2c7480bdf9e",                          # after it
        "https://www.ufcstats.com/fighter-details/1338e2c7480bdf9e",  # where it redirects
        "https://ufcstats.com/fighter-details/1338e2c7480bdf9e",
        "  /fighter-details/1338e2c7480bdf9e\n",
    ):
        assert canonical(href) == stored, href


def test_query_strings_survive_and_other_sites_are_left_alone():
    assert canonical("/statistics/events/completed?page=all") == "http://ufcstats.com/statistics/events/completed?page=all"
    assert canonical("https://www.ufc.com/event/ufc-fight-night") == "https://www.ufc.com/event/ufc-fight-night"
    assert canonical(None) == ""
    assert canonical("") == ""


OLD_ROW = """<table><tbody><tr class="b-fight-details__table-row b-fight-details__table-row__hover js-fight-details-click"
  data-link="http://ufcstats.com/fight-details/7de3df8199eafe71"><td class="b-fight-details__table-col">x</td></tr></tbody></table>"""
NEW_ROW = """<table><tbody><tr class="b-fight-details__table-row b-fight-details__table-row__hover row-clickable">
  <td class="b-fight-details__table-col"><a href="/fighter-details/009341ed974bad72">A</a></td>
  <td class="b-fight-details__table-col"><a href="/fight-details/7de3df8199eafe71">View</a></td></tr></tbody></table>"""
UPCOMING_ROW = """<table><tbody><tr class="b-fight-details__table-row b-fight-details__table-row__hover row-clickable">
  <td class="b-fight-details__table-col"><a href="/fighter-details/009341ed974bad72">A</a></td></tr></tbody></table>"""


def _rows(html):
    return BeautifulSoup(html, "html.parser").find_all("tr", class_=FIGHT_ROW_CLASS)


def test_fight_rows_and_links_are_found_in_old_and_new_markup():
    for html in (OLD_ROW, NEW_ROW):
        rows = _rows(html)
        assert len(rows) == 1
        assert fight_url(rows[0]) == "http://ufcstats.com/fight-details/7de3df8199eafe71"


def test_a_row_without_a_fight_page_gives_no_url():
    assert fight_url(_rows(UPCOMING_ROW)[0]) == ""
