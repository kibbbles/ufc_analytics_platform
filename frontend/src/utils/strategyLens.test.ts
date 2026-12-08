import { describe, expect, it } from 'vitest'
import type { BettingPick, UpcomingFight } from '@t/api'
import { PRESETS, SMALL_SAMPLE, placeBet, presetById, rankPresets, type Ranked } from './betting'
import {
  UPCOMING_PRESETS, asPick, betOutcome, boutBet, boutChips, boutSide, boutSides, hasLine, runsOnUpcoming, strategyRecord,
} from './strategyLens'

function fight(over: Partial<UpcomingFight> = {}, prob: number | null = 0.62): UpcomingFight {
  return {
    id: 'U1', event_id: 'E1', fighter_a_name: 'Charles Oliveira', fighter_b_name: 'Diego Lopes',
    fighter_a_id: 'A', fighter_b_id: 'B', weight_class: 'Lightweight', is_title_fight: false, is_interim_title: false,
    odds_a: -145, odds_b: 124, implied_prob_a: 0.592, implied_prob_b: 0.446,
    prediction: prob == null ? null : {
      win_prob_a: prob, win_prob_b: 1 - prob, method_ko_tko: null, method_sub: null, method_dec: null,
      model_version: 'win_loss_v1', features_json: null,
    },
    ...over,
  }
}

const preset = (id: string) => presetById(id)!.strategy

describe('UPCOMING_PRESETS', () => {
  it('is the 15 presets the upcoming fields can decide', () => {
    expect(UPCOMING_PRESETS.map((p) => p.id).sort()).toEqual([
      'dog-hunter', 'model-conviction-10', 'model-conviction-20', 'model-conviction-30', 'model-edge-10', 'model-edge-5',
      'model-edge-5-15', 'model-pick', 'model-underdog-plus150', 'model-vs-vegas', 'underdog', 'underdog-title',
      'vegas-pick', 'vegas-pick-model', 'vegas-pick-title',
    ])
  })

  it('leaves out strategies that need traits, situations or style', () => {
    for (const id of ['taller', 'hotter-streak', 'vegas-pick-main-event', 'better-striker', 'youth-movement']) {
      expect(runsOnUpcoming(preset(id))).toBe(false)
    }
    expect(() => boutSide(fight(), preset('taller'))).toThrow()
  })

  it('never reads the fields an upcoming bout leaves empty', () => {
    // Fill every placeholder with a value that would change a strategy reading it.
    const filled = (p: BettingPick): BettingPick => ({
      ...p, is_main_event: true, a_won: true, age_diff_years: -5, reach_diff_inches: 3, height_diff_inches: 2,
      win_streak_diff: 2, ufc_debut_b: true, layoff_days_a: 30, layoff_days_b: 400, ko_loss_last_b: true,
      weight_move_a: -1, weight_move_b: 1, style: { striking_offense: [90, 10] },
    })
    const bouts = [fight(), fight({ odds_a: 180, odds_b: -220, implied_prob_a: 0.357, implied_prob_b: 0.688 }, 0.45), fight({ is_title_fight: true }, 0.9)]
    for (const f of bouts) {
      const p = asPick(f)!
      for (const { strategy } of UPCOMING_PRESETS) expect(placeBet(filled(p), strategy)).toBe(placeBet(p, strategy))
    }
  })
})

describe('asPick', () => {
  it('takes the model pick and conviction the way the archive does', () => {
    const p = asPick(fight({}, 0.62))!
    expect(p.model_picked_a).toBe(true)
    expect(p.conviction).toBeCloseTo(0.24)
    expect(asPick(fight({}, 0.5))!.model_picked_a).toBe(true)
    expect(asPick(fight({}, 0.3))!.conviction).toBeCloseTo(0.4)
  })

  it('counts an interim belt as a title fight, as settled fights do', () => {
    expect(asPick(fight({ is_interim_title: true }))!.is_title_fight).toBe(true)
  })

  it('returns null without a line on both fighters', () => {
    expect(asPick(fight({ odds_b: null }))).toBeNull()
    expect(hasLine(fight({ implied_prob_a: null }))).toBe(false)
  })
})

describe('boutSide', () => {
  it('backs the favorite, the underdog, or no one at short underdog odds', () => {
    const f = fight() // Oliveira -145, Lopes +124
    expect(boutSide(f, preset('vegas-pick'))).toBe('a')
    expect(boutSide(f, preset('underdog'))).toBe('b')
    expect(boutSide(f, preset('dog-hunter'))).toBeNull()
    expect(boutSide(fight({ odds_a: 165, odds_b: -195 }), preset('dog-hunter'))).toBe('a')
  })

  it('bets the model only within its conviction and edge ranges', () => {
    const f = fight({}, 0.62) // conviction 24pp, edge over Vegas 62 - 59.2 = 2.8pp
    expect(boutSide(f, preset('model-conviction-20'))).toBe('a')
    expect(boutSide(f, preset('model-conviction-30'))).toBeNull()
    expect(boutSide(f, preset('model-edge-5'))).toBeNull()
    expect(boutSide(fight({}, 0.66), preset('model-edge-5-15'))).toBe('a')
  })

  it('bets title presets only on title fights', () => {
    expect(boutSide(fight(), preset('vegas-pick-title'))).toBeNull()
    expect(boutSide(fight({ is_title_fight: true }), preset('vegas-pick-title'))).toBe('a')
  })

  it('bets odds-only strategies without a prediction, and nothing without a line', () => {
    const noModel = fight({}, null)
    expect(boutSide(noModel, preset('vegas-pick'))).toBe('a')
    expect(boutSide(noModel, preset('model-pick'))).toBeNull()
    expect(Object.values(boutSides(fight({ odds_a: null, odds_b: null })))).toEqual(Array(15).fill(null))
  })
})

describe('boutChips', () => {
  const row = (id: string, rank: number, bets: number, profit = 100, luck = 500): Ranked => ({
    ...presetById(id)!, rank, bets, wins: 0, profit, roi: profit / (bets * 50), favProfit: 0, biggestWin: 0, worstSkid: 0, luck,
  })

  it('puts the best-ranked strategy on the fighter it backs, with a count of the others', () => {
    const ranked = [
      row('taller', 1, 239), // can't run on upcoming: left out
      row('dog-hunter', 2, 189),
      row('model-edge-5-15', 3, 54, 900, 716), // beyond luck
      row('vegas-pick', 18, 301),
      row('underdog', 29, 153),
      row('model-pick', 25, 218),
      row('underdog-title', 38, 12), // too few bets: left out
    ]
    const f = fight({ odds_a: 165, odds_b: -195, implied_prob_a: 0.377, implied_prob_b: 0.661, is_title_fight: true }, 0.25) // model 75% on B, 8.9pp over Vegas
    const c = boutChips(f, ranked)
    expect(c.a).toEqual({ top: expect.objectContaining({ id: 'dog-hunter', rank: 2 }), more: 1 })
    expect(c.b!.top).toMatchObject({ id: 'model-edge-5-15', rank: 3, bets: 54, beyondLuck: true })
    expect(c.b!.more).toBe(2)
    expect(c.list.a.map((x) => x.id)).toEqual(['dog-hunter', 'underdog'])
    expect(c.list.b.map((x) => [x.id, x.rank, x.beyondLuck])).toEqual([
      ['model-edge-5-15', 3, true], ['vegas-pick', 18, false], ['model-pick', 25, false],
    ])
  })

  it('has no chips on a bout without a line', () => {
    expect(boutChips(fight({ odds_a: null }), [row('vegas-pick', 1, 301)])).toEqual({ a: null, b: null, list: { a: [], b: [] } })
  })

  it('takes ranks straight from rankPresets', () => {
    const picks = Array.from({ length: 60 }, (_, i): BettingPick => ({
      ...asPick(fight({ id: `F${i}` }))!, event_date: `2026-01-${String((i % 28) + 1).padStart(2, '0')}`, a_won: i % 3 !== 0,
    }))
    const ranked = rankPresets(picks)
    expect(ranked.map((r) => r.rank)).toEqual(PRESETS.map((_, i) => i + 1))
    const c = boutChips(fight(), ranked)
    const vegas = ranked.find((r) => r.id === 'vegas-pick')!
    expect(vegas.bets).toBeGreaterThanOrEqual(SMALL_SAMPLE)
    expect([...c.list.a, ...c.list.b].find((x) => x.id === 'vegas-pick')!.rank).toBe(vegas.rank)
  })
})

describe('strategyRecord', () => {
  it('states the record the table and builder use, with when the bankroll ran out', () => {
    // 40 losing Vegas-pick bets at -200 drain $1,000 by $50 each: broke after 20.
    const picks = Array.from({ length: 40 }, (_, i): BettingPick => ({
      ...asPick(fight({ id: `F${i}` }))!, event_date: `2026-0${1 + Math.floor(i / 20)}-${String((i % 20) + 1).padStart(2, '0')}`, a_won: false,
    }))
    const ranked = rankPresets(picks)
    const r = strategyRecord(picks, ranked, presetById('vegas-pick')!)!
    expect(r.bets).toBe(20)
    expect(r.wonPct).toBe(0)
    expect(r.oddsPct).toBeCloseTo(0.592)
    expect(r.small).toBe(true)
    expect(r.brokeOn).toBe('2026-01-20')
    expect(r.rank).toBe(ranked.find((x) => x.id === 'vegas-pick')!.rank)
  })
})

describe('boutBet and betOutcome', () => {
  it('pays the backed fighter at their odds, and returns the stake on a draw or no contest', () => {
    const bet = boutBet(fight({ odds_a: 165, odds_b: -195 }), preset('dog-hunter'))!
    expect(bet).toMatchObject({ side: 'a', name: 'Charles Oliveira', odds: 165, stake: 50 })
    expect(bet.toWin).toBeCloseTo(82.5)
    expect(betOutcome(bet, { outcome: 'win', winner_side: 'a' })).toEqual({ kind: 'won', amount: 82.5 })
    expect(betOutcome(bet, { outcome: 'win', winner_side: 'b' })).toEqual({ kind: 'lost', amount: -50 })
    expect(betOutcome(bet, { outcome: 'draw', winner_side: null })).toEqual({ kind: 'push', amount: 0 })
    expect(boutBet(fight(), preset('dog-hunter'))).toBeNull()
  })
})

describe('chip labels', () => {
  it('gives every preset a unique short label that fits a 375px chip', () => {
    const chips = PRESETS.map((p) => p.chip)
    expect(new Set(chips).size).toBe(PRESETS.length)
    for (const c of chips) expect(c.length).toBeLessThanOrEqual(22)
  })
})
