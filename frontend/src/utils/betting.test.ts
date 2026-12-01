import { describe, expect, it } from 'vitest'
import type { BettingPick } from '@t/api'
import {
  CONV, EDGE, PCT, calibrate, rankPresets, runStrategy, strategyStats, upsets, type Strategy,
} from './betting'

function pick(over: Partial<BettingPick> = {}): BettingPick {
  return {
    fight_id: 'F1', event_name: 'UFC 1', event_date: '2026-05-01', weight_class: 'Lightweight',
    is_title_fight: false, fighter_a_id: 'A', fighter_a_name: 'Alpha One', fighter_b_id: 'B',
    fighter_b_name: 'Bravo Two', a_won: true, actual_method: 'KO/TKO', model_picked_a: true,
    win_prob_a: 0.6, conviction: 0.2, odds_a: -200, odds_b: 170, implied_prob_a: 0.667,
    implied_prob_b: 0.37, age_diff_years: -4, reach_diff_inches: 2, height_diff_inches: 1,
    win_streak_diff: 1, style: null, ...over,
  }
}

const strat = (s: Partial<Strategy>): Strategy =>
  ({ side: 'fav', conv: CONV, edge: EDGE, axes: [], lead: 0, mine: PCT, opp: PCT, cond: [], ...s })

describe('runStrategy', () => {
  it('pays a winning favorite at its odds and charges a losing bet the stake', () => {
    const picks = [pick(), pick({ fight_id: 'F2', a_won: false })]
    const [won, lost] = runStrategy(picks, strat({ side: 'fav' }), { stake: 100 })
    expect(won.pl).toBeCloseTo(50) // -200 pays $50 on $100
    expect(lost.pl).toBe(-100)
  })

  it('pays an underdog at plus odds and compares it with the favorite on the same fight', () => {
    const [bet] = runStrategy([pick({ a_won: false })], strat({ side: 'dog' }), { stake: 100 })
    expect(bet.a).toBe(false)
    expect(bet.pl).toBeCloseTo(170)
    expect(bet.fav).toBe(-100)
  })

  it('skips fights the side cannot decide instead of guessing', () => {
    const even = pick({ odds_a: -110, odds_b: -110 })
    const sameAge = pick({ age_diff_years: 0 })
    expect(runStrategy([even], strat({ side: 'fav' }), { stake: 100 })).toHaveLength(0)
    expect(runStrategy([sameAge], strat({ side: 'young' }), { stake: 100 })).toHaveLength(0)
  })

  it('measures edge for the backed fighter, not fighter A', () => {
    // Model gives B 40% where the odds imply 37%: a +3pp edge on B, -6.7pp on A.
    const f = pick()
    expect(runStrategy([f], strat({ side: 'dog', edge: [0, 30] }), { stake: 100 })).toHaveLength(1)
    expect(runStrategy([f], strat({ side: 'fav', edge: [0, 30] }), { stake: 100 })).toHaveLength(0)
  })

  it('reads style percentiles from the backed fighter and their opponent', () => {
    const f = pick({ style: { striking_offense: [30, 90] } })
    // Backing the better striker picks B (90th) against A (30th).
    const s = strat({ side: 'style', axes: ['striking_offense'], mine: [75, 100], opp: [0, 50] })
    const [bet] = runStrategy([f], s, { stake: 100 })
    expect(bet.a).toBe(false)
    // An unranked fighter leaves the fight out.
    expect(runStrategy([pick({ style: { striking_offense: [null, 90] } })], s, { stake: 100 })).toHaveLength(0)
  })

  it('with several skills, backs only a fighter ahead on every one', () => {
    const both = pick({ style: { experience: [80, 40], reach: [70, 20] } }) // A leads on both
    const split = pick({ fight_id: 'F2', style: { experience: [80, 40], reach: [20, 70] } })
    const close = pick({ fight_id: 'F3', style: { experience: [55, 50], reach: [90, 10] } }) // 5 pts on one
    const unranked = pick({ fight_id: 'F4', style: { experience: [80, 40], reach: [null, 10] } })
    const picks = [both, split, close, unranked]
    const s = strat({ side: 'style', axes: ['experience', 'reach'] })
    expect(runStrategy(picks, s, { stake: 100 }).map((b) => [b.f.fight_id, b.a])).toEqual([['F1', true], ['F3', true]])
    // A 10-point lead on each skill leaves out the near-tie.
    expect(runStrategy(picks, { ...s, lead: 10 }, { stake: 100 }).map((b) => b.f.fight_id)).toEqual(['F1'])
    // Any side with several skills keeps only fights where its fighter leads on all of them.
    expect(runStrategy(picks, { ...s, side: 'fav' }, { stake: 100 }).map((b) => b.f.fight_id)).toEqual(['F1', 'F3'])
    expect(runStrategy(picks, { ...s, side: 'dog' }, { stake: 100 })).toHaveLength(0)
  })

  it('filters by weight class and start date', () => {
    const picks = [pick(), pick({ fight_id: 'F2', weight_class: 'Flyweight', event_date: '2026-09-01' })]
    expect(runStrategy(picks, strat({}), { stake: 100, weightClass: 'Flyweight' })).toHaveLength(1)
    expect(runStrategy(picks, strat({}), { stake: 100, since: '2026-06-01' })[0].f.fight_id).toBe('F2')
  })
})

describe('strategyStats', () => {
  it('tracks the worst fall from a high point', () => {
    const picks = [pick(), pick({ fight_id: 'F2', a_won: false }), pick({ fight_id: 'F3', a_won: false })]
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
    expect(ranked.find((r) => r.name === 'Always the underdog')!.roi).toBeCloseTo(1.7)
  })
})

describe('calibrate', () => {
  it('buckets chances from 50% and leaves empty buckets out', () => {
    const b = calibrate([{ p: 0.52, won: true }, { p: 0.54, won: false }, { p: 0.85, won: true }])
    expect(b.map((x) => x.label)).toEqual(['50-55%', '80%+'])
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
    expect(list.map((u) => [u.f.fight_id, u.odds])).toEqual([['big', 400], ['small', 120]])
  })
})
