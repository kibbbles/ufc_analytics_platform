"""
Tests for the ESPN fallback of the upcoming-card scrape.

Covers what decides an outcome on a real card:
  - espn.py turns ESPN's scoreboard into our dates, names and places,
  - espn_identity.py matches a fighter only on exact name plus date of birth,
  - espn_upcoming.plan_event pairs ESPN's bouts with ours, and decides what is
    refreshed, added and removed,
  - run_upcoming.py uses the fallback only when UFCStats fails, and still exits 1.

Run from backend/:
    pytest scraper/tests/test_espn_fallback.py -v
"""

from datetime import date

import pytest

from scraper import espn
from scraper.espn_identity import Fighter, FighterIndex, Match
from scraper.espn_upcoming import CardBout, OurFight, is_placeholder, plan_event


# ---------------------------------------------------------------------------
# espn.py
# ---------------------------------------------------------------------------

def _scoreboard(event_name, event_date, comps, venue=None):
    return {'events': [{
        'id': '600', 'name': event_name, 'date': event_date,
        'status': {'type': {'state': 'pre'}},
        'venues': [venue] if venue else [],
        'competitions': comps,
    }]}


def _comp(cid, a, b, when='2026-12-13T03:00Z', status='STATUS_SCHEDULED'):
    return {
        'id': cid, 'date': when,
        'status': {'type': {'name': status, 'completed': False}},
        'competitors': [
            {'id': '1', 'order': 1, 'athlete': {'displayName': a}},
            {'id': '2', 'order': 2, 'athlete': {'displayName': b}},
        ],
    }


def test_a_us_evening_card_keeps_its_us_date():
    # Prelims at 23:00 UTC are still Saturday in the US; UFCStats dates the card Saturday.
    [ev] = espn.parse_scoreboard(_scoreboard('UFC 335: Oliveira vs Lopes', '2026-12-13T00:00Z', []))
    assert ev.local_date == date(2026, 12, 12)
    assert ev.is_numbered


def test_names_places_and_accents_read_as_ours():
    [ev] = espn.parse_scoreboard(_scoreboard(
        'UFC Fight Night: Adesanya vs Magomedov', '2026-12-05T15:00Z',
        [_comp('9', 'Jiří Procházka', 'Israel Adesanya')],
        venue={'address': {'city': 'Toronto', 'state': 'ON', 'country': 'Canada'}},
    ))
    assert ev.name == 'UFC Fight Night: Adesanya vs. Magomedov'
    assert ev.location == 'Toronto, Ontario, Canada'
    assert [c.name for c in ev.bouts[0].competitors] == ['Jiri Prochazka', 'Israel Adesanya']


def test_a_called_off_bout_is_marked_dropped():
    [ev] = espn.parse_scoreboard(_scoreboard('UFC 1', '2026-12-05T15:00Z', [
        _comp('1', 'A B', 'C D', status='STATUS_CANCELED'),
        _comp('2', 'E F', 'G H'),
    ]))
    assert [b.dropped for b in ev.bouts] == [True, False]


@pytest.mark.parametrize('name, ufc', [
    ('UFC 335: Oliveira vs. Lopes', True),
    ('UFC Fight Night: Pyfer vs. Nickal', True),
    ("Dana White's Contender Series: Season 10, Week 3", False),
    ('The Ultimate Fighter 31 Semifinal: McGregor vs. Chandler', False),
    ('The Ultimate Fighter 32 Finale', True),
])
def test_only_ufc_cards_count(name, ufc):
    assert espn.is_ufc_event(name) is ufc


def test_bout_labels():
    assert espn.weight_class({'type': {'text': 'Catchweight'}}) == 'Catch Weight'
    assert espn.weight_class({'type': {'text': "Women's Strawweight"}}) == "Women's Strawweight"
    assert espn.title_flags({'types': [{'text': 'UFC Heavyweight Title'}]}) == (True, False)
    assert espn.title_flags({'types': [{'text': 'UFC Interim Lightweight Title'}]}) == (True, True)
    assert espn.title_flags({}) == (False, False)


# ---------------------------------------------------------------------------
# espn_identity.py
# ---------------------------------------------------------------------------

ROMERO = Fighter('6f813990', 'Anthony Romero', 'http://ufcstats.com/fighter-details/6f81399074fcdbba', date(1988, 3, 2))
LEE = Fighter('35D5CN', 'YiSak Lee', None, date(2000, 1, 1))
INDEX = FighterIndex([ROMERO, LEE, Fighter('x1', 'Marcus McGhee', None, date(1990, 5, 1))])


def test_name_and_birth_date_match():
    assert INDEX.match('Marcus McGhee', date(1990, 5, 1)).fighter.id == 'x1'


def test_a_debutant_who_shares_a_name_is_not_matched():
    # UFC 332: a debutant Anthony Romero was predicted with the other man's record.
    m = INDEX.match('Anthony Romero', date(1999, 7, 7))
    assert m.fighter is None
    assert m.our_dobs == (date(1988, 3, 2),)   # logged beside ESPN's date


def test_a_name_without_a_birth_date_is_not_enough():
    assert INDEX.match('Marcus McGhee', None).fighter is None


def test_spacing_and_accents_do_not_split_a_name():
    # ESPN "Yi Sak Lee" is our "YiSak Lee"; a birth-date mismatch still refuses it.
    assert INDEX.match('Yi Sak Lee', date(2000, 1, 1)).fighter is LEE
    assert INDEX.match('Yi Sak Lee', date(2000, 1, 11)).fighter is None


# ---------------------------------------------------------------------------
# espn_upcoming.plan_event
# ---------------------------------------------------------------------------

def _f(fid, a_name, b_name, a_id=None, b_id=None, frozen=False, cid=None):
    return OurFight(fid, a_id, b_id, a_name, b_name, cid, frozen, bool(a_id and b_id))


def _m(fid=None):
    return Match(Fighter(fid, '', None, None) if fid else None, '' if fid else 'no match', ())


def _b(cid, a_name, b_name, a_id=None, b_id=None):
    return CardBout(cid, 0, (a_name, b_name), (_m(a_id), _m(b_id)), 'Bantamweight', False, False)


def test_a_bout_spelled_differently_is_refreshed_not_replaced():
    # ESPN "Mehemmedeli Osmanli" is UFCStats "Mahammadali Osmanli": deleting the row
    # would have dropped Andrusca vs. Osmanli's prediction.
    ours = [_f('F1', 'Pavel Andrusca', 'Mahammadali Osmanli', 'p1', 'o1')]
    plan = plan_event(ours, [_b('c1', 'Pavel Andrusca', 'Mehemmedeli Osmanli', a_id='p1')])
    assert [(f.id, b.competition_id) for f, b in plan.updates] == [('F1', 'c1')]
    assert not plan.inserts and not plan.removals


def test_a_new_opponent_is_a_new_bout():
    ours = [_f('F1', 'Israel Adesanya', 'Shara Magomedov', 'a1', 's1')]
    plan = plan_event(ours, [_b('c1', 'Israel Adesanya', 'Someone Else', a_id='a1', b_id='z9')])
    assert [b.competition_id for b in plan.inserts] == ['c1']
    assert [f.id for f in plan.removals] == ['F1']


def test_corner_order_does_not_matter_for_pairing():
    ours = [_f('F1', 'Luke Riley', 'Gabriel Santos', 'r1', 'g1')]
    plan = plan_event(ours, [_b('c1', 'Gabriel Santos', 'Luke Riley', a_id='g1', b_id='r1')])
    assert len(plan.updates) == 1


def test_a_frozen_fight_is_never_removed():
    ours = [_f('F1', 'A A', 'B B', 'a', 'b', frozen=True), _f('F2', 'C C', 'D D', 'c', 'd')]
    plan = plan_event(ours, [_b('c2', 'C C', 'D D', 'c', 'd')])
    assert not plan.removals
    assert [f.id for f, _ in plan.kept] == ['F1']


def test_a_short_card_from_espn_removes_nothing():
    ours = [_f(f'F{i}', f'A{i} X', f'B{i} Y', f'a{i}', f'b{i}') for i in range(6)]
    plan = plan_event(ours, [_b('c0', 'A0 X', 'B0 Y', 'a0', 'b0'), _b('c1', 'A1 X', 'B1 Y', 'a1', 'b1')])
    assert not plan.removals and len(plan.kept) == 4


def test_a_bout_once_paired_keeps_its_espn_id():
    ours = [_f('F1', 'Old Name', 'Other Name', cid='c1')]
    plan = plan_event(ours, [_b('c1', 'New Spelling', 'Different Too')])
    assert [f.id for f, _ in plan.updates] == ['F1']


@pytest.mark.parametrize('name, slot', [('TBA', True), ('Opponent TBA', True), ('TBD', True), ('Tabatha Ricci', False)])
def test_placeholders(name, slot):
    assert is_placeholder(name) is slot


# ---------------------------------------------------------------------------
# run_upcoming.py
# ---------------------------------------------------------------------------

@pytest.fixture()
def pipeline(monkeypatch):
    from scraper import run_upcoming
    calls = []

    class Scraper:
        ok = True

        def run(self, dry_run=False):
            calls.append('ufcstats')
            return Scraper.ok

    monkeypatch.setattr(run_upcoming, 'UpcomingScraper', Scraper)
    monkeypatch.setattr(run_upcoming, 'espn_fallback_run', lambda dry_run=False: calls.append('espn') or True)
    monkeypatch.setattr(run_upcoming, 'sections_run', lambda dry_run=False: calls.append('sections') or True)
    monkeypatch.setattr(run_upcoming, 'compute_run', lambda dry_run=False: calls.append('predict') or True)
    monkeypatch.setattr('sys.argv', ['run_upcoming.py'])
    return run_upcoming, Scraper, calls


def test_espn_is_not_used_when_ufcstats_works(pipeline):
    run_upcoming, _, calls = pipeline
    run_upcoming.main()
    assert calls == ['ufcstats', 'sections', 'predict']


def test_espn_steps_in_and_the_run_still_fails(pipeline):
    run_upcoming, Scraper, calls = pipeline
    Scraper.ok = False
    with pytest.raises(SystemExit) as exit_:
        run_upcoming.main()
    assert exit_.value.code == 1
    assert calls == ['ufcstats', 'espn', 'sections', 'predict']
