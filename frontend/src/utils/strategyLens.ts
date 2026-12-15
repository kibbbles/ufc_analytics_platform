/**
 * Betting Insights strategies applied to an upcoming bout, for the Upcoming
 * page's Betting Analytics.
 *
 * Every preset runs here. The odds, the model and the title flag come with each
 * bout; age, height, reach, streak, layoff, situations and style percentiles
 * come in its traits, built before the fight the same way as a settled pick's.
 * A bout without traits (a fighter not in the database yet) is skipped by every
 * strategy that reads them, and a trait that is unknown skips the bout too,
 * exactly as on Betting Insights.
 *
 * A bout is judged by placeBet, the same rules Betting Insights scores settled
 * fights with, and strategies are ranked and judged on luck by rankPresets and
 * beyondLuck, the same code as the Ranked strategies table and the builder.
 */
import type { BettingPick, UpcomingFight } from '@t/api'
import { sideSurname } from './fightSides'
import {
  DEFAULT_STAKE,
  PRESETS,
  SMALL_SAMPLE,
  START,
  affordable,
  beyondLuck,
  payout,
  placeBet,
  runStrategy,
  strategyStats,
  type Cond,
  type Preset,
  type Ranked,
  type Side,
  type Strategy,
} from './betting'

const LINE_SIDES = new Set<Side>(['fav', 'dog', 'model'])
const LINE_CONDS = new Set<Cond>(['plus150', 'title'])

/**
 * True when the strategy reads a bout's traits, false when the odds, the
 * model and the title flag are enough to decide it.
 */
export const needsTraits = (s: Strategy) =>
  !(
    s.sides.every(k => LINE_SIDES.has(k)) &&
    s.axes.length === 0 &&
    s.cond.every(k => LINE_CONDS.has(k))
  )

/** Fighter A, fighter B, or no bet. */
export type BoutSide = 'a' | 'b' | null

/** True when the bout has a betting line for both fighters; without one, no strategy bets it. */
export const hasLine = (f: UpcomingFight) =>
  f.odds_a != null && f.odds_b != null && f.implied_prob_a != null && f.implied_prob_b != null

/**
 * The bout in the shape placeBet reads, or null without a line. Model fields
 * follow the archive: the model picks A at 50% or more, and conviction is how
 * far its favorite's chance is above 50%, doubled.
 *
 * Traits are copied as they come. Without them they are empty or false, and
 * boutSide keeps every strategy that reads them away from the bout. An unknown
 * main event is not a main event, so a main-event strategy skips it. The
 * result is a placeholder no strategy reads.
 */
export function asPick(f: UpcomingFight): BettingPick | null {
  if (!hasLine(f)) return null
  const t = f.traits
  const pa = f.prediction?.win_prob_a ?? null
  const pb = f.prediction?.win_prob_b ?? (pa == null ? null : 1 - pa)
  return {
    fight_id: f.id,
    event_name: null,
    event_date: '',
    weight_class: f.weight_class,
    // Settled fights count an interim belt as a title fight too.
    is_title_fight: f.is_title_fight || f.is_interim_title,
    is_interim_title: f.is_interim_title,
    is_main_event: t?.is_main_event ?? false,
    fighter_a_id: f.fighter_a_id,
    fighter_a_name: f.fighter_a_name,
    fighter_b_id: f.fighter_b_id,
    fighter_b_name: f.fighter_b_name,
    fighter_a_last: f.fighter_a_last,
    fighter_b_last: f.fighter_b_last,
    a_won: false,
    actual_method: null,
    model_picked_a: pa == null ? null : pa >= 0.5,
    win_prob_a: pa,
    conviction: pa == null || pb == null ? null : (Math.max(pa, pb) - 0.5) * 2,
    odds_a: f.odds_a!,
    odds_b: f.odds_b!,
    implied_prob_a: f.implied_prob_a!,
    implied_prob_b: f.implied_prob_b!,
    age_diff_years: t?.age_diff_years ?? null,
    reach_diff_inches: t?.reach_diff_inches ?? null,
    height_diff_inches: t?.height_diff_inches ?? null,
    win_streak_diff: t?.win_streak_diff ?? null,
    ufc_debut_a: t?.ufc_debut_a ?? false,
    ufc_debut_b: t?.ufc_debut_b ?? false,
    layoff_days_a: t?.layoff_days_a ?? null,
    layoff_days_b: t?.layoff_days_b ?? null,
    ko_loss_last_a: t?.ko_loss_last_a ?? false,
    ko_loss_last_b: t?.ko_loss_last_b ?? false,
    weight_move_a: t?.weight_move_a ?? null,
    weight_move_b: t?.weight_move_b ?? null,
    style: t?.style ?? null,
  }
}

/** True when the strategy can't judge this bout because it has no traits. */
export const missingTraits = (f: UpcomingFight, s: Strategy) => !f.traits && needsTraits(s)

/** Who this strategy bets on in the bout, or null for no bet. */
export function boutSide(f: UpcomingFight, s: Strategy): BoutSide {
  if (missingTraits(f, s)) return null
  const p = asPick(f)
  if (!p) return null
  const a = placeBet(p, s)
  return a == null ? null : a ? 'a' : 'b'
}

/** Each preset's side in the bout, by preset id. */
export const boutSides = (f: UpcomingFight): Record<string, BoutSide> =>
  Object.fromEntries(PRESETS.map(p => [p.id, boutSide(f, p.strategy)]))

/** One strategy in a bout's list. */
export interface LensEntry {
  id: string
  name: string
  /** The preset's short label, for chips. */
  chip: string
  /** Position on the Ranked strategies table, best return first. */
  rank: number
  /** Profit per dollar staked over the settled fights. */
  roi: number
  bets: number
  /** Bets won; the rest lost. */
  wins: number
  /** Whether its result is bigger than normal luck, as the builder judges it. */
  beyondLuck: boolean
}

/** The chip on one fighter: the best-ranked strategy backing them and how many others do. */
export interface Chip {
  top: LensEntry
  more: number
}

export interface BoutChips {
  a: Chip | null
  b: Chip | null
  /** Every ranked strategy betting the bout, best rank first, by the fighter it backs. */
  list: { a: LensEntry[]; b: LensEntry[] }
}

/**
 * The All strategies view of a bout. Only ranked strategies (SMALL_SAMPLE+
 * bets) count. There is
 * deliberately no per-fighter tally: the strategies overlap, so a count would
 * read as evidence it isn't.
 *
 * `ranked` is rankPresets over the settled picks, so ranks match Betting Insights.
 */
export function boutChips(f: UpcomingFight, ranked: Ranked[]): BoutChips {
  const list: BoutChips['list'] = { a: [], b: [] }
  for (const r of [...ranked].sort((x, y) => x.rank - y.rank)) {
    if (r.bets < SMALL_SAMPLE) continue
    const side = boutSide(f, r.strategy)
    if (!side) continue
    list[side].push({
      id: r.id,
      name: r.name,
      chip: r.chip,
      rank: r.rank,
      roi: r.roi,
      bets: r.bets,
      wins: r.wins,
      beyondLuck: beyondLuck(r.profit, r.luck),
    })
  }
  const chip = (l: LensEntry[]): Chip | null =>
    l.length ? { top: l[0], more: l.length - 1 } : null
  return { a: chip(list.a), b: chip(list.b), list }
}

/** How many strategies a bout's list shows before "Show all". */
export const LIST_TOP = 5

/**
 * The strategies a bout's list shows, by the fighter they back: every one, or
 * the LIST_TOP best-ranked across both fighters. Each fighter's chip strategy
 * is always shown, so tapping a chip never opens a list without it; that can
 * make one more than LIST_TOP.
 */
export function listShown(c: BoutChips, all: boolean): BoutChips['list'] {
  if (all) return c.list
  const top = new Set(
    [...c.list.a, ...c.list.b]
      .sort((x, y) => x.rank - y.rank)
      .slice(0, LIST_TOP)
      .map(e => e.id),
  )
  if (c.a) top.add(c.a.top.id)
  if (c.b) top.add(c.b.top.id)
  return { a: c.list.a.filter(e => top.has(e.id)), b: c.list.b.filter(e => top.has(e.id)) }
}

/** A strategy's record on Betting Insights, as the single-strategy view states it. */
export interface StrategyRecord {
  rank: number
  bets: number
  wins: number
  roi: number
  /** Share of its bets that won. */
  wonPct: number
  /** Average chance the odds gave its bets, from the implied probability of each backed fighter. */
  oddsPct: number
  beyondLuck: boolean
  /** Fewer than SMALL_SAMPLE bets: ranked after every other strategy. */
  small: boolean
  /** Event date of the last bet the $1,000 bankroll could cover, when it ran out before the last fight. */
  brokeOn: string | null
}

/**
 * The record behind a strategy's line on the Upcoming card: the same bets,
 * stake and bankroll as the Ranked strategies table and the builder.
 */
export function strategyRecord(
  picks: BettingPick[],
  ranked: Ranked[],
  p: Preset,
): StrategyRecord | null {
  const r = ranked.find(x => x.id === p.id)
  if (!r) return null
  const all = runStrategy(picks, p.strategy, { stake: DEFAULT_STAKE })
  const bets = affordable(all, DEFAULT_STAKE)
  const s = strategyStats(bets, DEFAULT_STAKE, START)
  const implied = bets.reduce((t, b) => t + (b.a ? b.f.implied_prob_a : b.f.implied_prob_b), 0)
  return {
    rank: r.rank,
    bets: s.bets,
    wins: s.wins,
    roi: s.roi,
    wonPct: s.bets ? s.wins / s.bets : 0,
    oddsPct: s.bets ? implied / s.bets : 0,
    beyondLuck: beyondLuck(s.profit, s.luck),
    small: s.bets < SMALL_SAMPLE,
    brokeOn: bets.length < all.length && bets.length ? bets[bets.length - 1].f.event_date : null,
  }
}

/** The bet a strategy places on a bout at the default stake, or null for no bet. */
export interface BoutBet {
  side: 'a' | 'b'
  name: string
  /** The surname to show, from fighter_details when the fighter is in the DB. */
  last: string
  odds: number
  stake: number
  /** Profit if it wins. */
  toWin: number
}

export function boutBet(f: UpcomingFight, s: Strategy): BoutBet | null {
  const side = boutSide(f, s)
  if (!side) return null
  const odds = (side === 'a' ? f.odds_a : f.odds_b)!
  const name = (side === 'a' ? f.fighter_a_name : f.fighter_b_name) ?? 'TBA'
  const last = sideSurname(f, side) || name
  return { side, name, last, odds, stake: DEFAULT_STAKE, toWin: payout(odds) * DEFAULT_STAKE }
}

/** How a placed bet came out, once the fight has a result. A draw or no contest returns the stake. */
export function betOutcome(
  bet: BoutBet,
  result: { outcome: 'win' | 'draw' | 'no_contest'; winner_side: 'a' | 'b' | null },
): { kind: 'won' | 'lost' | 'push'; amount: number } | null {
  if (result.outcome !== 'win') return { kind: 'push', amount: 0 }
  if (!result.winner_side) return null
  return result.winner_side === bet.side
    ? { kind: 'won', amount: bet.toWin }
    : { kind: 'lost', amount: -bet.stake }
}
