import type { ReactNode } from 'react'
import { RangeSlider } from '@components/common'
import { AXES, CONDS, CONV, EDGE, LEAD_MAX, PCT, SIDES, rankedOnAll, type Cond, type Range, type Strategy } from '@utils/betting'
import type { BettingPick } from '@t/api'

export interface Slip extends Strategy {
  /** Weight class, or '' for all. */
  wc: string
  stake: number
}

interface Props {
  slip: Slip
  onChange: (next: Partial<Slip>) => void
  picks: BettingPick[]
  weightClasses: string[]
  betCount: number
}

const ord = (n: number) => n + (n % 100 >= 11 && n % 100 <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] ?? 'th')

function rangeText([l, h]: Range, [min, max]: Range, signed: boolean) {
  const f = (v: number) => `${signed && v > 0 ? '+' : ''}${v}pp`
  if (l <= min && h >= max) return 'Any'
  if (l <= min) return `${f(h)} or less`
  if (h >= max) return `${f(l)} or more`
  return `${f(l)} to ${f(h)}`
}

function pctText([l, h]: Range) {
  if (l <= 0 && h >= 100) return 'Any'
  if (l <= 0) return `${ord(h)} or lower`
  if (h >= 100) return `${ord(l)} or higher`
  return `${ord(l)} to ${ord(h)}`
}

const SECTION = 'border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] px-4 py-3 last:border-0'
const HINT = 'mt-0.5 text-xs text-[var(--color-text-muted)]'
const FIELD =
  'mt-1 w-full min-h-11 rounded-md border border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-white dark:bg-[var(--color-bg)] px-2.5 text-base focus:outline-none focus:ring-2 focus:ring-[var(--color-primary)]'

function Label({ children, value }: { children: ReactNode; value?: string }) {
  return (
    <p className="mb-2 flex justify-between gap-2 text-xs font-semibold text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
      <span>{children}</span>
      {value && (
        <span className="font-mono tabular-nums text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">{value}</span>
      )}
    </p>
  )
}

function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={`min-h-11 rounded-md border px-3 text-sm transition-transform active:scale-[0.97] ${
        on
          ? 'border-[var(--color-primary)] bg-[var(--color-primary)] font-semibold text-white'
          : 'border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-white dark:bg-[var(--color-bg)] active:border-[var(--color-primary)]'
      }`}
    >
      {children}
    </button>
  )
}

/** The left column of the builder: who to back, and when. */
export default function StrategySlip({ slip, onChange, picks, weightClasses, betCount }: Props) {
  const pool = slip.wc ? picks.filter((f) => f.weight_class === slip.wc) : picks
  const ranked = rankedOnAll(pool, slip.axes)
  const many = slip.axes.length > 1

  const toggleAxis = (k: string) =>
    onChange({ axes: slip.axes.includes(k) ? slip.axes.filter((a) => a !== k) : [...slip.axes, k] })

  const toggle = (k: Cond) => {
    let cond = slip.cond.includes(k) ? slip.cond.filter((c) => c !== k) : [...slip.cond, k]
    // Favorite and underdog only exclude each other.
    if (k === 'onlyfav') cond = cond.filter((c) => c !== 'onlydog')
    if (k === 'onlydog') cond = cond.filter((c) => c !== 'onlyfav')
    onChange({ cond })
  }

  return (
    <div className="rounded-xl border border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-[var(--color-surface-light)] dark:bg-[var(--color-surface)]">
      <h2 className="flex justify-between border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] px-4 py-3 text-md font-semibold">
        <span>Strategy slip</span>
        <span className="font-mono font-medium tabular-nums text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
          {betCount} {betCount === 1 ? 'bet' : 'bets'}
        </span>
      </h2>

      <div className={SECTION}>
        <Label>Back the</Label>
        <div className="flex flex-wrap gap-1.5">
          {SIDES.map(([k, l]) => (
            <Chip
              key={k}
              on={slip.side === k}
              // Style edge needs a skill to compare, so it starts on striking offense.
              onClick={() => onChange(k === 'style' && !slip.axes.length ? { side: k, axes: ['striking_offense'] } : { side: k })}
            >
              {l}
            </Chip>
          ))}
        </div>
      </div>

      <div className={SECTION}>
        <Label value={rangeText(slip.conv, CONV, false)}>Model conviction</Label>
        <RangeSlider min={CONV[0]} max={CONV[1]} step={5} value={slip.conv} onChange={(conv) => onChange({ conv })} label="Model conviction" />
        <p className={HINT}>How far apart the model has the two fighters. 20pp means 60% vs 40%.</p>
        <div className="mt-3">
          <Label value={rangeText(slip.edge, EDGE, true)}>Model edge over Vegas</Label>
        </div>
        <RangeSlider min={EDGE[0]} max={EDGE[1]} step={5} value={slip.edge} onChange={(edge) => onChange({ edge })} label="Model edge over Vegas" />
        <p className={HINT}>The model&apos;s chance for your fighter minus the chance the odds imply.</p>
      </div>

      <div className={SECTION}>
        <Label>Weight class</Label>
        <select value={slip.wc} onChange={(e) => onChange({ wc: e.target.value })} aria-label="Weight class" className={FIELD}>
          <option value="">All</option>
          {weightClasses.map((w) => <option key={w}>{w}</option>)}
        </select>
        <p className={HINT}>Percentiles rank a fighter against active fighters in their own division.</p>

        <div className="mt-3.5">
          <Label value={many ? `${slip.axes.length} skills` : undefined}>Style matchup</Label>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {AXES.map(([k, l]) => (
            <Chip key={k} on={slip.axes.includes(k)} onClick={() => toggleAxis(k)}>{l}</Chip>
          ))}
        </div>
        <p className={HINT}>Pick one or more. With more than one, your fighter has to be ahead on every one.</p>
        {many && (
          <>
            <div className="mt-3">
              <Label value={slip.lead ? `Over ${slip.lead} pts` : 'Any'}>Minimum lead on each skill</Label>
            </div>
            <RangeSlider
              min={0}
              max={LEAD_MAX}
              step={5}
              value={[slip.lead, LEAD_MAX]}
              onChange={([lead]) => onChange({ lead })}
              label="Lead on each skill"
              minOnly
            />
            <p className={HINT}>
              Your fighter has to be ahead by more than this on every skill, not in total. 80th against 40th on striking
              offense is a 40-point lead there.
            </p>
          </>
        )}
        {slip.axes.length === 1 && (
          <>
            <div className="mt-3">
              <Label value={pctText(slip.mine)}>Your fighter</Label>
            </div>
            <RangeSlider min={PCT[0]} max={PCT[1]} step={5} value={slip.mine} onChange={(mine) => onChange({ mine })} label="Your fighter's percentile" />
            <div className="mt-2.5">
              <Label value={pctText(slip.opp)}>Opponent</Label>
            </div>
            <RangeSlider min={PCT[0]} max={PCT[1]} step={5} value={slip.opp} onChange={(opp) => onChange({ opp })} label="Opponent's percentile" />
            <p className={HINT}>
              Same percentiles as the fight page&apos;s style comparison, as of the day before the bout. 100th is the best in the division.
            </p>
          </>
        )}
        {slip.side === 'style' && !slip.axes.length ? (
          <p className="mt-1.5 text-xs text-[var(--color-text-muted)]">Style edge backs the higher-ranked fighter. Pick a skill to use it.</p>
        ) : slip.axes.length ? (
          <p className="mt-1.5 text-xs text-[var(--color-text-muted)]">
            Both fighters are ranked on {many ? 'all of these' : 'this'} in {ranked} of {pool.length} fights
            {slip.wc ? ' at this weight' : ''}. Debuts and fighters with under 3 fights at the weight have no percentile.
          </p>
        ) : null}
      </div>

      <div className={SECTION}>
        <Label>Only when</Label>
        <div className="flex flex-wrap gap-1.5">
          {CONDS.map(([k, l]) => (
            <Chip key={k} on={slip.cond.includes(k)} onClick={() => toggle(k)}>{l}</Chip>
          ))}
        </div>
      </div>

      <div className={SECTION}>
        <label className="block max-w-[50%] text-xs text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
          Stake per fight ($)
          <input
            type="number"
            inputMode="decimal"
            min={1}
            defaultValue={slip.stake}
            onChange={(e) => onChange({ stake: Math.max(1, Number(e.target.value) || 100) })}
            className={`${FIELD} font-mono tabular-nums`}
          />
        </label>
      </div>
    </div>
  )
}
