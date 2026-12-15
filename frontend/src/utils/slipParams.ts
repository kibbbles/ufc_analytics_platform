/**
 * The Betting Insights builder's strategy in the URL, so Back, a reload and a
 * shared link open the same strategy.
 *
 * A strategy that is exactly a preset is written as ?preset=<id>, the same
 * link the Upcoming page's "Open in the builder" uses. Anything else is
 * written field by field, each only when it differs from the default:
 *
 *   back=model,dog   who to back (traits the same fighter must have)
 *   conv=20_60       conviction range, in percentage points
 *   edge=-5_15       edge over Vegas range, in percentage points
 *   skills=a,b       style axes; lead=10 is the lead on each with two or more
 *   mine=75_100      with one skill, the backed fighter's percentile range
 *   opp=0_50         and the opponent's
 *   when=plus150     odds, age gap, title and situation filters
 *
 * plus wc= (weight class), stake= and range= (1M, 3M, 6M), which go with a
 * preset too. Anything unreadable falls back to its default, never an error.
 */
import {
  AXES,
  CONDS,
  CONV,
  DEFAULT_STAKE,
  DEFAULT_STRATEGY,
  EDGE,
  LEAD_MAX,
  PCT,
  PRESETS,
  SIDES,
  SITUATIONS,
  START,
  presetById,
  type Cond,
  type Range,
  type Side,
  type Strategy,
} from './betting'

export interface SlipState extends Strategy {
  wc: string
  stake: number
}

export const RANGE_IDS = ['1M', '3M', '6M', 'All'] as const
export type RangeId = (typeof RANGE_IDS)[number]

/** Every key this module writes; a write sets each one or removes it. */
export const SLIP_KEYS = [
  'preset',
  'back',
  'conv',
  'edge',
  'skills',
  'lead',
  'mine',
  'opp',
  'when',
  'wc',
  'stake',
  'range',
] as const

const SIDE_KEYS = new Set<string>(SIDES.map(s => s[0]))
const AXIS_KEYS = new Set<string>(AXES.map(a => a[0]))
const COND_KEYS = new Set<string>([...CONDS, ...SITUATIONS].map(c => c[0]))

const sameSet = (a: readonly string[], b: readonly string[]) =>
  a.length === b.length && a.every(x => b.includes(x))
const sameRange = (a: Range, b: Range) => a[0] === b[0] && a[1] === b[1]

/** True when two strategies make the same bets: the same fields, in any order. */
export function sameStrategy(a: Strategy, b: Strategy): boolean {
  return (
    sameSet(a.sides, b.sides) &&
    sameRange(a.conv, b.conv) &&
    sameRange(a.edge, b.edge) &&
    sameSet(a.axes, b.axes) &&
    a.lead === b.lead &&
    sameRange(a.mine, b.mine) &&
    sameRange(a.opp, b.opp) &&
    sameSet(a.cond, b.cond)
  )
}

const rangeParam = (r: Range, full: Range) => (sameRange(r, full) ? null : `${r[0]}_${r[1]}`)
const listParam = (xs: readonly string[]) => (xs.length ? xs.join(',') : null)

/** The URL params for a builder state: every SLIP_KEYS key, null where it is the default. */
export function slipToParams(
  slip: SlipState,
  range: RangeId,
): Record<(typeof SLIP_KEYS)[number], string | null> {
  const preset = PRESETS.find(p => sameStrategy(p.strategy, slip))
  const d = DEFAULT_STRATEGY
  const fields =
    preset || sameStrategy(slip, d)
      ? {
          back: null,
          conv: null,
          edge: null,
          skills: null,
          lead: null,
          mine: null,
          opp: null,
          when: null,
        }
      : {
          back: sameSet(slip.sides, d.sides) ? null : listParam(slip.sides),
          conv: rangeParam(slip.conv, CONV),
          edge: rangeParam(slip.edge, EDGE),
          skills: listParam(slip.axes),
          lead: slip.lead ? String(slip.lead) : null,
          mine: rangeParam(slip.mine, PCT),
          opp: rangeParam(slip.opp, PCT),
          when: listParam(slip.cond),
        }
  return {
    // The default strategy is "Always the Vegas pick", but a bare builder link says that already.
    preset: preset && !sameStrategy(slip, d) ? preset.id : null,
    ...fields,
    wc: slip.wc || null,
    stake: slip.stake === DEFAULT_STAKE ? null : String(slip.stake),
    range: range === 'All' ? null : range,
  }
}

function readRange(raw: string | null, [min, max]: Range): Range | null {
  const m = raw?.match(/^(-?\d+(?:\.\d+)?)_(-?\d+(?:\.\d+)?)$/)
  if (!m) return null
  const lo = Math.max(min, Math.min(max, Number(m[1])))
  const hi = Math.max(min, Math.min(max, Number(m[2])))
  return lo <= hi ? [lo, hi] : null
}

function readList<T extends string>(raw: string | null, valid: Set<string>): T[] {
  if (!raw) return []
  return [...new Set(raw.split(','))].filter(x => valid.has(x)) as T[]
}

/** The builder state a URL describes. */
export function paramsToSlip(params: URLSearchParams): { slip: SlipState; range: RangeId } {
  const base: Strategy = presetById(params.get('preset'))?.strategy ?? DEFAULT_STRATEGY
  let sides = readList<Side>(params.get('back'), SIDE_KEYS)
  // The Vegas pick and the underdog can't be the same fighter.
  if (sides.includes('fav') && sides.includes('dog')) sides = sides.filter(s => s !== 'dog')
  const lead = Number(params.get('lead'))
  const stake = Number(params.get('stake'))
  const range = RANGE_IDS.find(r => r === params.get('range')) ?? 'All'
  return {
    slip: {
      sides: sides.length ? sides : base.sides,
      conv: readRange(params.get('conv'), CONV) ?? base.conv,
      edge: readRange(params.get('edge'), EDGE) ?? base.edge,
      axes: params.has('skills') ? readList<string>(params.get('skills'), AXIS_KEYS) : base.axes,
      lead:
        params.has('lead') && Number.isFinite(lead)
          ? Math.max(0, Math.min(LEAD_MAX, lead))
          : base.lead,
      mine: readRange(params.get('mine'), PCT) ?? base.mine,
      opp: readRange(params.get('opp'), PCT) ?? base.opp,
      cond: params.has('when') ? readList<Cond>(params.get('when'), COND_KEYS) : base.cond,
      wc: params.get('wc') ?? '',
      stake: Number.isFinite(stake) && stake > 0 ? Math.min(START, stake) : DEFAULT_STAKE,
    },
    range,
  }
}
