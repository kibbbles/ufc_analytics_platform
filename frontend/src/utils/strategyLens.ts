/**
 * Betting Insights strategies applied to an upcoming bout, for the Upcoming
 * page's Betting Analytics.
 *
 * Only strategies that the upcoming API's fields can decide run here: the
 * Vegas pick or underdog, the model's pick, conviction, edge over Vegas, odds
 * of +150 or longer, and title fights. The rest need height, reach, age,
 * streak, layoff or style percentiles before the fight, which the upcoming API
 * doesn't return yet.
 *
 * A bout is judged by placeBet, the same rules Betting Insights scores settled
 * fights with, and strategies are ranked and judged on luck by rankPresets and
 * beyondLuck, the same code as the Ranked strategies table and the builder.
 */
import type { BettingPick, UpcomingFight } from '@t/api'
import { PRESETS, SMALL_SAMPLE, beyondLuck, placeBet, type Cond, type Ranked, type Side, type Strategy } from './betting'

const UPCOMING_SIDES = new Set<Side>(['fav', 'dog', 'model'])
const UPCOMING_CONDS = new Set<Cond>(['plus150', 'title'])

/** True when the upcoming API's fields are enough to decide this strategy's bets. */
export const runsOnUpcoming = (s: Strategy) =>
  s.sides.every((k) => UPCOMING_SIDES.has(k)) && s.axes.length === 0 && s.cond.every((k) => UPCOMING_CONDS.has(k))

/** The presets the Upcoming page can show, in PRESETS order. */
export const UPCOMING_PRESETS = PRESETS.filter((p) => runsOnUpcoming(p.strategy))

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
 * Fields no upcoming-ready strategy reads (traits, situations, style, the
 * result) are empty or false. runsOnUpcoming keeps every other strategy away
 * from them.
 */
export function asPick(f: UpcomingFight): BettingPick | null {
  if (!hasLine(f)) return null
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
    is_main_event: false,
    fighter_a_id: f.fighter_a_id,
    fighter_a_name: f.fighter_a_name,
    fighter_b_id: f.fighter_b_id,
    fighter_b_name: f.fighter_b_name,
    a_won: false,
    actual_method: null,
    model_picked_a: pa == null ? null : pa >= 0.5,
    win_prob_a: pa,
    conviction: pa == null || pb == null ? null : (Math.max(pa, pb) - 0.5) * 2,
    odds_a: f.odds_a!,
    odds_b: f.odds_b!,
    implied_prob_a: f.implied_prob_a!,
    implied_prob_b: f.implied_prob_b!,
    age_diff_years: null,
    reach_diff_inches: null,
    height_diff_inches: null,
    win_streak_diff: null,
    ufc_debut_a: false,
    ufc_debut_b: false,
    layoff_days_a: null,
    layoff_days_b: null,
    ko_loss_last_a: false,
    ko_loss_last_b: false,
    weight_move_a: null,
    weight_move_b: null,
    style: null,
  }
}

/** Who this strategy bets on in the bout, or null for no bet. Throws for a strategy the upcoming API can't decide. */
export function boutSide(f: UpcomingFight, s: Strategy): BoutSide {
  if (!runsOnUpcoming(s)) throw new Error('This strategy needs fields the upcoming API does not return')
  const p = asPick(f)
  if (!p) return null
  const a = placeBet(p, s)
  return a == null ? null : a ? 'a' : 'b'
}

/** Each upcoming-ready preset's side in the bout, by preset id. */
export const boutSides = (f: UpcomingFight): Record<string, BoutSide> =>
  Object.fromEntries(UPCOMING_PRESETS.map((p) => [p.id, boutSide(f, p.strategy)]))

/** One strategy in a bout's list. */
export interface LensEntry {
  id: string
  name: string
  /** Position on the Ranked strategies table, best return first. */
  rank: number
  /** Profit per dollar staked over the settled fights. */
  roi: number
  bets: number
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
 * bets) count, and only those the upcoming API can decide. There is
 * deliberately no per-fighter tally: the strategies overlap, so a count would
 * read as evidence it isn't.
 *
 * `ranked` is rankPresets over the settled picks, so ranks match Betting Insights.
 */
export function boutChips(f: UpcomingFight, ranked: Ranked[]): BoutChips {
  const list: BoutChips['list'] = { a: [], b: [] }
  for (const r of [...ranked].sort((x, y) => x.rank - y.rank)) {
    if (r.bets < SMALL_SAMPLE || !runsOnUpcoming(r.strategy)) continue
    const side = boutSide(f, r.strategy)
    if (!side) continue
    list[side].push({ id: r.id, name: r.name, rank: r.rank, roi: r.roi, bets: r.bets, beyondLuck: beyondLuck(r.profit, r.luck) })
  }
  const chip = (l: LensEntry[]): Chip | null => (l.length ? { top: l[0], more: l.length - 1 } : null)
  return { a: chip(list.a), b: chip(list.b), list }
}
