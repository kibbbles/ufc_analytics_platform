import { describe, expect, it } from 'vitest'
import type { BettingPick } from '@t/api'
import {
  CONV,
  EDGE,
  PCT,
  affordable,
  calibrate,
  presetById,
  PRESETS,
  confidenceBand,
  rankPresets,
  readBoardSort,
  runStrategy,
  SMALL_SAMPLE,
  sortBoard,
  strategyStats,
  toggleSide,
  upsets,
  type Strategy,
} from './betting'

function pick(over: Partial<BettingPick> = {}): BettingPick {
  return {
    fight_id: 'F1',
    event_name: 'UFC 1',
    event_date: '2026-05-01',
    weight_class: 'Lightweight',
    is_title_fight: false,
    fighter_a_id: 'A',
    fighter_a_name: 'Alpha One',
    fighter_b_id: 'B',
    fighter_b_name: 'Bravo Two',
    a_won: true,
    actual_method: 'KO/TKO',
    model_picked_a: true,
    win_prob_a: 0.6,
    conviction: 0.2,
    odds_a: -200,
    odds_b: 170,
    implied_prob_a: 0.667,
    implied_prob_b: 0.37,
    age_diff_years: -4,
    reach_diff_inches: 2,
    height_diff_inches: 1,
    win_streak_diff: 1,
    is_main_event: false,
    is_interim_title: false,
    ufc_debut_a: false,
    ufc_debut_b: false,
    layoff_days_a: 120,
    layoff_days_b: 200,
    ko_loss_last_a: false,
    ko_loss_last_b: false,
    weight_move_a: 0,
    weight_move_b: 0,
    style: null,
    ...over,
  }
}

const strat = (s: Partial<Strategy>): Strategy => ({
  sides: ['fav'],
  conv: CONV,
  edge: EDGE,
  axes: [],
  lead: 0,
  mine: PCT,
  opp: PCT,
  cond: [],
  ...s,
})

describe('runStrategy', () => {
  it('pays a winning favorite at its odds and charges a losing bet the stake', () => {
    const picks = [pick(), pick({ fight_id: 'F2', a_won: false })]
    const [won, lost] = runStrategy(picks, strat({ sides: ['fav'] }), { stake: 100 })
    expect(won.pl).toBeCloseTo(50) // -200 pays $50 on $100
    expect(lost.pl).toBe(-100)
  })

  it('pays an underdog at plus odds and compares it with the favorite on the same fight', () => {
    const [bet] = runStrategy([pick({ a_won: false })], strat({ sides: ['dog'] }), { stake: 100 })
    expect(bet.a).toBe(false)
    expect(bet.pl).toBeCloseTo(170)
    expect(bet.fav).toBe(-100)
  })

  it('skips fights the side cannot decide instead of guessing', () => {
    const even = pick({ odds_a: -110, odds_b: -110 })
    const sameAge = pick({ age_diff_years: 0 })
    expect(runStrategy([even], strat({ sides: ['fav'] }), { stake: 100 })).toHaveLength(0)
    expect(runStrategy([sameAge], strat({ sides: ['young'] }), { stake: 100 })).toHaveLength(0)
  })

  it('measures edge for the backed fighter, not fighter A', () => {
    // Model gives B 40% where the odds imply 37%: a +3pp edge on B, -6.7pp on A.
    const f = pick()
    expect(runStrategy([f], strat({ sides: ['dog'], edge: [0, 30] }), { stake: 100 })).toHaveLength(
      1,
    )
    expect(runStrategy([f], strat({ sides: ['fav'], edge: [0, 30] }), { stake: 100 })).toHaveLength(
      0,
    )
  })

  it('reads style percentiles from the backed fighter and their opponent', () => {
    const f = pick({ style: { striking_offense: [30, 90] } })
    // Backing the better striker picks B (90th) against A (30th).
    const s = strat({ sides: ['style'], axes: ['striking_offense'], mine: [75, 100], opp: [0, 50] })
    const [bet] = runStrategy([f], s, { stake: 100 })
    expect(bet.a).toBe(false)
    // An unranked fighter leaves the fight out.
    expect(
      runStrategy([pick({ style: { striking_offense: [null, 90] } })], s, { stake: 100 }),
    ).toHaveLength(0)
  })

  it('with several skills, backs only a fighter ahead on every one', () => {
    const both = pick({ style: { experience: [80, 40], reach: [70, 20] } }) // A leads on both
    const split = pick({ fight_id: 'F2', style: { experience: [80, 40], reach: [20, 70] } })
    const close = pick({ fight_id: 'F3', style: { experience: [55, 50], reach: [90, 10] } }) // 5 pts on one
    const unranked = pick({ fight_id: 'F4', style: { experience: [80, 40], reach: [null, 10] } })
    const picks = [both, split, close, unranked]
    const s = strat({ sides: ['style'], axes: ['experience', 'reach'] })
    expect(runStrategy(picks, s, { stake: 100 }).map(b => [b.f.fight_id, b.a])).toEqual([
      ['F1', true],
      ['F3', true],
    ])
    // A 10-point lead on each skill leaves out the near-tie.
    expect(runStrategy(picks, { ...s, lead: 10 }, { stake: 100 }).map(b => b.f.fight_id)).toEqual([
      'F1',
    ])
    // Any side with several skills keeps only fights where its fighter leads on all of them.
    expect(
      runStrategy(picks, { ...s, sides: ['fav'] }, { stake: 100 }).map(b => b.f.fight_id),
    ).toEqual(['F1', 'F3'])
    expect(runStrategy(picks, { ...s, sides: ['dog'] }, { stake: 100 })).toHaveLength(0)
  })

  it('filters by weight class and start date', () => {
    const picks = [
      pick(),
      pick({ fight_id: 'F2', weight_class: 'Flyweight', event_date: '2026-09-01' }),
    ]
    expect(runStrategy(picks, strat({}), { stake: 100, weightClass: 'Flyweight' })).toHaveLength(1)
    expect(runStrategy(picks, strat({}), { stake: 100, since: '2026-06-01' })[0].f.fight_id).toBe(
      'F2',
    )
  })
})

describe('strategyStats', () => {
  it('tracks the worst fall from a high point', () => {
    const picks = [
      pick(),
      pick({ fight_id: 'F2', a_won: false }),
      pick({ fight_id: 'F3', a_won: false }),
    ]
    const s = strategyStats(runStrategy(picks, strat({}), { stake: 100 }), 100, 1000)
    expect(s.bets).toBe(3)
    expect(s.wins).toBe(1)
    expect(s.profit).toBeCloseTo(-150)
    expect(s.worstSkid).toBe(-200)
    expect(s.biggestWin).toBeCloseTo(50)
  })
})

describe('rankPresets', () => {
  it('puts the best return first', () => {
    const ranked = rankPresets([pick({ a_won: false })])
    expect(ranked[0].roi).toBeGreaterThanOrEqual(ranked.at(-1)!.roi)
    expect(ranked.find(r => r.name === 'Always the underdog')!.roi).toBeCloseTo(1.7)
  })
})

describe('calibrate', () => {
  it('buckets chances from 50% and leaves empty buckets out', () => {
    const b = calibrate([
      { p: 0.52, won: true },
      { p: 0.54, won: false },
      { p: 0.85, won: true },
    ])
    expect(b.map(x => x.label)).toEqual(['50-55%', '80%+'])
    expect(b[0]).toMatchObject({ actual: 0.5, fights: 2 })
  })
})

describe('upsets', () => {
  it('lists underdogs who won, longest odds first', () => {
    const list = upsets([
      pick({ fight_id: 'small', a_won: false, odds_b: 120 }),
      pick({ fight_id: 'chalk' }),
      pick({ fight_id: 'big', a_won: false, odds_b: 400 }),
    ])
    expect(list.map(u => [u.f.fight_id, u.odds])).toEqual([
      ['big', 400],
      ['small', 120],
    ])
  })
})

describe('stacked traits', () => {
  it('backs a fighter only when they have every chosen trait', () => {
    // A is the favorite, younger, longer and taller; B has been out longer.
    const f = pick()
    expect(runStrategy([f], strat({ sides: ['fav', 'young', 'tall'] }), { stake: 100 })[0].a).toBe(
      true,
    )
    expect(runStrategy([f], strat({ sides: ['fresh'] }), { stake: 100 })[0].a).toBe(true)
    // The traits split between the fighters: no bet.
    expect(runStrategy([f], strat({ sides: ['dog', 'young'] }), { stake: 100 })).toHaveLength(0)
    // Any undecidable trait leaves the fight out.
    expect(
      runStrategy([pick({ height_diff_inches: 0 })], strat({ sides: ['fav', 'tall'] }), {
        stake: 100,
      }),
    ).toHaveLength(0)
    expect(
      runStrategy([pick({ layoff_days_b: null, ufc_debut_b: true })], strat({ sides: ['fresh'] }), {
        stake: 100,
      }),
    ).toHaveLength(0)
  })

  it('toggles traits, never empties the list, and swaps Vegas pick and underdog', () => {
    expect(toggleSide(['fav'], 'young')).toEqual(['fav', 'young'])
    expect(toggleSide(['fav', 'young'], 'fav')).toEqual(['young'])
    expect(toggleSide(['fav'], 'fav')).toEqual(['fav'])
    expect(toggleSide(['fav', 'young'], 'dog')).toEqual(['young', 'dog'])
  })
})

describe('fighter situations', () => {
  it('reads the situation from the side of the fighter backed', () => {
    const f = pick({
      ko_loss_last_b: true,
      layoff_days_b: 400,
      weight_move_b: 1,
      weight_move_a: -1,
      is_main_event: true,
    })
    for (const k of ['oppko', 'opprust', 'oppup', 'medown', 'main'] as const) {
      expect(runStrategy([f], strat({ sides: ['fav'], cond: [k] }), { stake: 100 })).toHaveLength(1)
      // Backing B makes A the opponent, and A is in none of these situations.
      if (k !== 'main')
        expect(runStrategy([f], strat({ sides: ['dog'], cond: [k] }), { stake: 100 })).toHaveLength(
          0,
        )
    }
    const debut = pick({ ufc_debut_b: true, layoff_days_b: null })
    expect(runStrategy([debut], strat({ cond: ['oppdebut'] }), { stake: 100 })).toHaveLength(1)
    expect(runStrategy([pick()], strat({ cond: ['oppdebut'] }), { stake: 100 })).toHaveLength(0)
  })
})

describe('affordable', () => {
  it('stops betting once the bankroll cannot cover the stake', () => {
    const lost = Array.from({ length: 5 }, (_, i) => pick({ fight_id: `L${i}`, a_won: false }))
    const bets = runStrategy(lost, strat({}), { stake: 300 })
    // $1,000 covers three $300 losses; $100 left cannot cover a fourth.
    expect(affordable(bets, 300)).toHaveLength(3)
    expect(affordable(runStrategy(lost, strat({}), { stake: 100 }), 100)).toHaveLength(5)
  })
})

describe('confidenceBand', () => {
  it('starts at the bankroll, widens with more bets, and is the same every time', () => {
    const picks = Array.from({ length: 40 }, (_, i) => pick({ fight_id: `F${i}` }))
    const bets = runStrategy(picks, strat({}), { stake: 50 })
    const [lo, hi] = confidenceBand(bets, 50)
    expect(lo).toHaveLength(41)
    expect([lo[0], hi[0]]).toEqual([1000, 1000])
    expect(hi[40] - lo[40]).toBeGreaterThan(hi[5] - lo[5])
    expect(confidenceBand(bets, 50)).toEqual([lo, hi])
    // Never below zero: a simulated bettor stops once broke.
    expect(
      Math.min(...confidenceBand(runStrategy(picks, strat({}), { stake: 500 }), 500)[0]),
    ).toBeGreaterThanOrEqual(0)
  })
})

describe('rankPresets ordering', () => {
  it('ranks strategies with too few bets after every other strategy', () => {
    // 60 fights: the Vegas pick bets all of them, narrow strategies only a few.
    const picks = Array.from({ length: 60 }, (_, i) =>
      pick({
        fight_id: `F${i}`,
        event_date: `2026-01-${String((i % 28) + 1).padStart(2, '0')}`,
        a_won: i % 3 !== 0,
        is_main_event: i < 5,
      }),
    )
    const ranked = rankPresets(picks)
    const firstSmall = ranked.findIndex(r => r.bets < SMALL_SAMPLE)
    expect(firstSmall).toBeGreaterThan(0)
    expect(ranked.slice(firstSmall).every(r => r.bets < SMALL_SAMPLE)).toBe(true)
    expect(ranked.slice(firstSmall).some(r => r.roi > ranked[0].roi)).toBe(true) // a lucky small one would have topped it
  })
})

describe('sortBoard', () => {
  const row = (name: string, bets: number, wins: number, profit: number) => ({
    name,
    bets,
    wins,
    profit,
    roi: bets ? profit / (bets * 50) : 0,
  })
  const rows = [
    row('Big, low win rate', 300, 120, 900), // 40%, +6.0%
    row('Big, high win rate', 200, 140, -400), // 70%, -4.0%
    row('Mid', 100, 60, 200), // 60%, +4.0%
    row('Small and lucky', 10, 9, 600), // 90%, +120%
    row('Small', 40, 20, -100), // 50%, -5.0%
    row('No bets', 0, 0, 0),
  ]
  const names = (by: Parameters<typeof sortBoard>[1], dir: Parameters<typeof sortBoard>[2]) =>
    sortBoard(rows, by, dir).map(r => r.name)

  it('sorts Record by win rate, not by wins', () => {
    expect(names('record', 'desc').slice(0, 3)).toEqual([
      'Big, high win rate',
      'Mid',
      'Big, low win rate',
    ])
  })

  it('keeps small samples below the ranked group in either direction, sorted the same way', () => {
    expect(names('return', 'desc')).toEqual([
      'Big, low win rate',
      'Mid',
      'Big, high win rate',
      'Small and lucky',
      'Small',
      'No bets',
    ])
    expect(names('return', 'asc')).toEqual([
      'Big, high win rate',
      'Mid',
      'Big, low win rate',
      'Small',
      'Small and lucky',
      'No bets',
    ])
    expect(names('profit', 'asc')).toEqual([
      'Big, high win rate',
      'Mid',
      'Big, low win rate',
      'Small',
      'No bets',
      'Small and lucky',
    ])
  })

  it('sorts Bets by count', () => {
    expect(names('bets', 'desc')).toEqual([
      'Big, low win rate',
      'Big, high win rate',
      'Mid',
      'Small',
      'Small and lucky',
      'No bets',
    ])
  })

  it('opens on the default, return best first, for a missing or unknown sort', () => {
    expect(readBoardSort(new URLSearchParams(''))).toEqual({ by: 'return', dir: 'desc' })
    expect(readBoardSort(new URLSearchParams('sort=wins&dir=asc'))).toEqual({
      by: 'return',
      dir: 'desc',
    })
    expect(readBoardSort(new URLSearchParams('sort=record&dir=asc'))).toEqual({
      by: 'record',
      dir: 'asc',
    })
    expect(readBoardSort(new URLSearchParams('sort=profit'))).toEqual({ by: 'profit', dir: 'desc' })
  })
})

describe('preset ids', () => {
  it('gives every preset a unique, link-safe id', () => {
    const ids = PRESETS.map(p => p.id)
    expect(new Set(ids).size).toBe(PRESETS.length)
    for (const id of ids) expect(id).toMatch(/^[a-z0-9]+(-[a-z0-9]+)*$/)
  })

  it('finds a preset by id and ignores an unknown one', () => {
    expect(presetById('dog-hunter')!.name).toBe('Dog hunter (+150 or longer)')
    expect(presetById('nope')).toBeUndefined()
    expect(presetById(null)).toBeUndefined()
  })
})
