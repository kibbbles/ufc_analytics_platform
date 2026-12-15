import { useEffect, useRef, useState, type ReactNode } from 'react'
import { RangeSlider } from '@components/common'
import {
  AXES,
  CONDS,
  CONV,
  EDGE,
  LEAD_MAX,
  PCT,
  SIDES,
  SITUATIONS,
  START,
  condLabel,
  isFull,
  money,
  pctText,
  rangeText,
  rankedOnAll,
  sideLabel,
  toggleSide,
  type Cond,
  type Side,
  type Strategy,
} from '@utils/betting'
import type { BettingPick } from '@t/api'

export interface Slip extends Strategy {
  /** Weight class, or '' for all. */
  wc: string
  stake: number
}

interface Props {
  slip: Slip
  onChange: (next: Partial<Slip>) => void
  /** Back to the default strategy. */
  onReset: () => void
  /** Nothing to reset. */
  isDefault: boolean
  /** How many bets the slip would make with these changes; 0 greys a choice out. */
  count: (next: Partial<Slip>) => number
  picks: BettingPick[]
  weightClasses: string[]
  betCount: number
  /** Profit so far, for the bankroll in the phone sheet's header. */
  profit: number
  /** On a phone the slip is a bottom sheet; on wider screens it is always open beside the result. */
  open: boolean
  onClose: () => void
}

const SECTION =
  'border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] px-4 py-3 last:border-0'
const HINT = 'mt-0.5 text-xs text-[var(--color-text-muted)]'
const FIELD =
  'mt-1 w-full min-h-11 rounded-md border border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-white dark:bg-[var(--color-bg)] px-2.5 text-base focus:outline-none focus:ring-2 focus:ring-[var(--color-primary)]'
const SURFACE = 'bg-[var(--color-surface-light)] dark:bg-[var(--color-surface)]'
const UP = 'text-[var(--color-success-light)] dark:text-[var(--color-success)]'
const DOWN = 'text-[var(--color-error-light)] dark:text-[var(--color-error)]'

const X_ICON = (size: number) => (
  <svg
    width={size}
    height={size}
    fill="none"
    viewBox="0 0 24 24"
    stroke="currentColor"
    strokeWidth={2.5}
    aria-hidden="true"
  >
    <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
  </svg>
)

function Label({ children, value }: { children: ReactNode; value?: string }) {
  return (
    <p className="mb-2 flex justify-between gap-2 text-xs font-semibold text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
      <span>{children}</span>
      {value && (
        <span className="font-mono tabular-nums text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
          {value}
        </span>
      )}
    </p>
  )
}

/** A choice that would leave no bets is disabled: greyed out and struck through. */
function Chip({
  on,
  off,
  onClick,
  children,
}: {
  on: boolean
  off?: boolean
  onClick: () => void
  children: ReactNode
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      disabled={off}
      onClick={onClick}
      className={`min-h-11 rounded-md border px-3 text-sm transition-transform enabled:active:scale-[0.97] disabled:cursor-not-allowed disabled:line-through disabled:opacity-35 ${
        on
          ? 'border-[var(--color-primary)] bg-[var(--color-primary)] font-semibold text-white'
          : 'border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-white dark:bg-[var(--color-bg)] enabled:active:border-[var(--color-primary)]'
      }`}
    >
      {children}
    </button>
  )
}

/** One selection, pinned at the top of the slip; the X takes it back out. */
function Tag({ label, side, onRemove }: { label: string; side?: boolean; onRemove?: () => void }) {
  const cls = `inline-flex min-h-10 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-3 text-[13px] bg-white dark:bg-[var(--color-bg)] ${
    side
      ? 'border-[var(--color-primary)]'
      : 'border-[var(--color-border-light)] dark:border-[var(--color-border)]'
  }`
  if (!onRemove) return <span className={cls}>{label}</span>
  return (
    <button
      type="button"
      onClick={onRemove}
      aria-label={`Remove ${label}`}
      className={`${cls} pr-2.5 active:border-[var(--color-primary)]`}
    >
      {label}
      <span className="text-[var(--color-text-muted)]">{X_ICON(14)}</span>
    </button>
  )
}

/** Everything picked, as tags, with what each X resets. */
function tagsFor(
  slip: Slip,
  onChange: (n: Partial<Slip>) => void,
): { key: string; label: string; side?: boolean; remove?: () => void }[] {
  const t: { key: string; label: string; side?: boolean; remove?: () => void }[] = []
  slip.sides.forEach((k, i) =>
    t.push({
      key: 's' + k,
      side: true,
      label: (i ? '' : 'Backing ') + sideLabel(k),
      // A strategy always backs someone, so the last trait has no X.
      remove:
        slip.sides.length > 1 ? () => onChange({ sides: toggleSide(slip.sides, k) }) : undefined,
    }),
  )
  if (!isFull(slip.conv, CONV))
    t.push({
      key: 'conv',
      label: 'Conviction ' + rangeText(slip.conv, CONV, false),
      remove: () => onChange({ conv: CONV }),
    })
  if (!isFull(slip.edge, EDGE))
    t.push({
      key: 'edge',
      label: 'Edge ' + rangeText(slip.edge, EDGE, true),
      remove: () => onChange({ edge: EDGE }),
    })
  if (slip.wc) t.push({ key: 'wc', label: slip.wc, remove: () => onChange({ wc: '' }) })
  for (const a of slip.axes) {
    t.push({
      key: 'ax' + a,
      label: AXES.find(x => x[0] === a)![1],
      remove: () => onChange({ axes: slip.axes.filter(x => x !== a) }),
    })
  }
  if (slip.axes.length > 1 && slip.lead)
    t.push({
      key: 'lead',
      label: `Over ${slip.lead} pts each`,
      remove: () => onChange({ lead: 0 }),
    })
  if (slip.axes.length === 1 && !isFull(slip.mine, PCT))
    t.push({
      key: 'mine',
      label: 'Yours ' + pctText(slip.mine),
      remove: () => onChange({ mine: PCT }),
    })
  if (slip.axes.length === 1 && !isFull(slip.opp, PCT))
    t.push({
      key: 'opp',
      label: 'Opponent ' + pctText(slip.opp),
      remove: () => onChange({ opp: PCT }),
    })
  for (const k of slip.cond)
    t.push({
      key: 'c' + k,
      label: condLabel(k),
      remove: () => onChange({ cond: slip.cond.filter(c => c !== k) }),
    })
  return t
}

/**
 * The stake box. While it has focus it shows exactly what was typed, so the
 * cursor is never fought; otherwise, and after blur, the clamped stake.
 */
function StakeInput({ stake, onChange }: { stake: number; onChange: (n: number) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  return (
    <input
      type="number"
      inputMode="decimal"
      min={1}
      max={START}
      value={draft ?? String(stake)}
      onFocus={() => setDraft(String(stake))}
      onBlur={() => setDraft(null)}
      onChange={e => {
        setDraft(e.target.value)
        const v = Number(e.target.value)
        if (v > 0) onChange(Math.min(START, v))
      }}
      className={`${FIELD} font-mono tabular-nums`}
    />
  )
}

/** The builder's strategy: who to back, and when. Beside the result on wide screens, a bottom sheet on a phone. */
export default function StrategySlip({
  slip,
  onChange,
  onReset,
  isDefault,
  count,
  picks,
  weightClasses,
  betCount,
  profit,
  open,
  onClose,
}: Props) {
  const pool = slip.wc ? picks.filter(f => f.weight_class === slip.wc) : picks
  const ranked = rankedOnAll(pool, slip.axes)
  const many = slip.axes.length > 1
  const sheet = useRef<HTMLDivElement>(null)
  const tagRow = useRef<HTMLDivElement>(null)
  const [moreTags, setMoreTags] = useState(false)

  const setSides = (sides: Side[]) =>
    // Style edge needs a skill to compare, so it starts on striking offense.
    onChange(
      sides.includes('style') && !slip.axes.length
        ? { sides, axes: ['striking_offense'] }
        : { sides },
    )
  const toggleAxis = (k: string) =>
    onChange({ axes: slip.axes.includes(k) ? slip.axes.filter(a => a !== k) : [...slip.axes, k] })
  const toggle = (k: Cond) =>
    onChange({ cond: slip.cond.includes(k) ? slip.cond.filter(c => c !== k) : [...slip.cond, k] })
  const empty = (next: Partial<Slip>) => count(next) === 0

  // Phone sheet: focus moves into it, Escape closes it, and the page behind stops scrolling.
  useEffect(() => {
    if (!open) return
    sheet.current?.focus({ preventScroll: true })
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    const wide = matchMedia('(min-width: 768px)')
    const grow = () => {
      if (wide.matches) onClose()
    }
    document.addEventListener('keydown', key)
    wide.addEventListener('change', grow)
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', key)
      wide.removeEventListener('change', grow)
      document.body.style.overflow = overflow
    }
  }, [open, onClose])

  const tags = tagsFor(slip, onChange)
  // On a phone the tags are one row that scrolls sideways; fade the edge while more are past it.
  useEffect(() => {
    const row = tagRow.current
    if (!row) return
    const edge = () => setMoreTags(row.scrollWidth > row.clientWidth + row.scrollLeft + 2)
    edge()
    row.addEventListener('scroll', edge, { passive: true })
    const ro = new ResizeObserver(edge)
    ro.observe(row)
    return () => {
      row.removeEventListener('scroll', edge)
      ro.disconnect()
    }
  }, [tags.length])

  // On a phone the sheet turns visible at once on open, so focus can move in, and
  // hidden only once it has slid away.
  return (
    <div
      id="strategy-slip"
      ref={sheet}
      tabIndex={-1}
      role={open ? 'dialog' : undefined}
      aria-modal={open || undefined}
      aria-label="Strategy slip"
      className={`${SURFACE} border-[var(--color-border-light)] outline-none dark:border-[var(--color-border)]
        fixed inset-x-0 bottom-0 z-[60] max-h-[85dvh] overflow-y-auto overscroll-contain rounded-t-2xl border border-b-0 motion-reduce:transition-none
        ${
          open
            ? 'visible translate-y-0 [transition:transform_.25s_ease,visibility_0s]'
            : 'invisible translate-y-full [transition:transform_.25s_ease,visibility_0s_.25s]'
        }
        md:visible md:static md:z-auto md:max-h-none md:translate-y-0 md:overflow-visible md:rounded-xl md:border-b md:transition-none`}
    >
      <div
        className={`${SURFACE} sticky top-0 z-10 rounded-t-2xl border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] md:static md:rounded-t-xl`}
      >
        <div
          className="mx-auto mt-2 h-1 w-9 rounded-full bg-[var(--color-border-light)] dark:bg-[var(--color-border)] md:hidden"
          aria-hidden="true"
        />
        <h2 className="flex items-center justify-between gap-2.5 px-4 py-3 text-md font-semibold">
          <span>Strategy slip</span>
          <span className="flex items-center gap-2.5">
            <span className="font-mono font-medium tabular-nums text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
              {betCount} {betCount === 1 ? 'bet' : 'bets'}
            </span>
            <span
              className={`font-mono font-bold tabular-nums md:hidden ${profit >= 0 ? UP : DOWN}`}
            >
              {money(START + profit)}
            </span>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close strategy slip"
              className="-my-2 -mr-3 inline-flex h-11 w-11 items-center justify-center rounded-md text-[var(--color-text-muted)] active:bg-[var(--color-border-light)] active:text-[var(--color-text-primary-light)] dark:active:bg-[var(--color-border)] dark:active:text-[var(--color-text-primary)] md:hidden"
            >
              {X_ICON(20)}
            </button>
          </span>
        </h2>
        <div
          ref={tagRow}
          aria-label="Your selections"
          style={
            moreTags
              ? {
                  maskImage: 'linear-gradient(to right, #000 85%, transparent)',
                  WebkitMaskImage: 'linear-gradient(to right, #000 85%, transparent)',
                }
              : undefined
          }
          className="flex gap-1.5 overflow-x-auto px-4 pb-2.5 [scrollbar-width:none] md:flex-wrap md:overflow-visible md:[mask-image:none]"
        >
          {tags.map(t => (
            <Tag key={t.key} label={t.label} side={t.side} onRemove={t.remove} />
          ))}
          {tags.length > 1 && (
            // Wider screens have Reset in the pinned summary above.
            <button
              type="button"
              onClick={onReset}
              className="min-h-10 shrink-0 whitespace-nowrap rounded-md px-2.5 text-sm font-semibold text-[var(--color-text-secondary-light)] active:bg-[var(--color-border-light)] dark:text-[var(--color-text-secondary)] dark:active:bg-[var(--color-border)] md:hidden"
            >
              Clear all
            </button>
          )}
        </div>
      </div>

      <div className={SECTION}>
        <Label>Back the</Label>
        <div className="flex flex-wrap gap-1.5">
          {SIDES.map(([k, l]) => {
            const on = slip.sides.includes(k)
            const next = toggleSide(slip.sides, k)
            return (
              <Chip
                key={k}
                on={on}
                off={
                  !on &&
                  empty({
                    sides: next,
                    axes: k === 'style' && !slip.axes.length ? ['striking_offense'] : slip.axes,
                  })
                }
                onClick={() => setSides(next)}
              >
                {l}
              </Chip>
            )
          })}
        </div>
        <p className={HINT}>
          Pick one or more. With several, you only bet when one fighter is all of them, like
          younger, taller and the Vegas pick.
        </p>
      </div>

      <div className={SECTION}>
        <Label value={rangeText(slip.conv, CONV, false)}>Model conviction</Label>
        <RangeSlider
          min={CONV[0]}
          max={CONV[1]}
          step={5}
          value={slip.conv}
          onChange={conv => onChange({ conv })}
          label="Model conviction"
        />
        <p className={HINT}>How far apart the model has the two fighters. 20pp means 60% vs 40%.</p>
        <div className="mt-3">
          <Label value={rangeText(slip.edge, EDGE, true)}>Model edge over Vegas</Label>
        </div>
        <RangeSlider
          min={EDGE[0]}
          max={EDGE[1]}
          step={5}
          value={slip.edge}
          onChange={edge => onChange({ edge })}
          label="Model edge over Vegas"
        />
        <p className={HINT}>
          How much more the model likes your fighter than the odds do: the model&apos;s win chance
          minus the odds&apos; chance, with the bookmaker&apos;s cut taken out. If the odds give
          your fighter 40% and the model 50%, the edge is +10pp. Below zero, the odds like them more
          than the model does.
        </p>
      </div>

      <div className={SECTION}>
        <Label>Weight class</Label>
        <select
          value={slip.wc}
          onChange={e => onChange({ wc: e.target.value })}
          aria-label="Weight class"
          className={FIELD}
        >
          <option value="">All</option>
          {weightClasses.map(w => (
            <option key={w} disabled={w !== slip.wc && empty({ wc: w })}>
              {w}
            </option>
          ))}
        </select>
        <p className={HINT}>
          Percentiles rank a fighter against active fighters in their own division.
        </p>

        <div className="mt-3.5">
          <Label value={many ? `${slip.axes.length} skills` : undefined}>Style matchup</Label>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {AXES.map(([k, l]) => {
            const on = slip.axes.includes(k)
            return (
              <Chip
                key={k}
                on={on}
                off={!on && empty({ axes: [...slip.axes, k] })}
                onClick={() => toggleAxis(k)}
              >
                {l}
              </Chip>
            )
          })}
        </div>
        <p className={HINT}>
          Pick one or more. With more than one, your fighter has to be ahead on every one.
        </p>
        {many && (
          <>
            <div className="mt-3">
              <Label value={slip.lead ? `Over ${slip.lead} pts` : 'Any'}>
                Minimum lead on each skill
              </Label>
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
              Your fighter has to be ahead by more than this on every skill, not in total. 80th
              against 40th on striking offense is a 40-point lead there.
            </p>
          </>
        )}
        {slip.axes.length === 1 && (
          <>
            <div className="mt-3">
              <Label value={pctText(slip.mine)}>Your fighter</Label>
            </div>
            <RangeSlider
              min={PCT[0]}
              max={PCT[1]}
              step={5}
              value={slip.mine}
              onChange={mine => onChange({ mine })}
              label="Your fighter's percentile"
            />
            <div className="mt-2.5">
              <Label value={pctText(slip.opp)}>Opponent</Label>
            </div>
            <RangeSlider
              min={PCT[0]}
              max={PCT[1]}
              step={5}
              value={slip.opp}
              onChange={opp => onChange({ opp })}
              label="Opponent's percentile"
            />
            <p className={HINT}>
              Same percentiles as the fight page&apos;s style comparison, as of the day before the
              bout. 100th is the best in the division.
            </p>
          </>
        )}
        {slip.sides.includes('style') && !slip.axes.length ? (
          <p className="mt-1.5 text-xs text-[var(--color-text-muted)]">
            Style edge backs the higher-ranked fighter. Pick a skill to use it.
          </p>
        ) : slip.axes.length ? (
          <p className="mt-1.5 text-xs text-[var(--color-text-muted)]">
            Both fighters are ranked on {many ? 'all of these' : 'this'} in {ranked} of{' '}
            {pool.length} fights
            {slip.wc ? ' at this weight' : ''}. Debuts and fighters with under 3 fights at the
            weight have no percentile.
          </p>
        ) : null}
      </div>

      <div className={SECTION}>
        <Label>Only when</Label>
        <div className="flex flex-wrap gap-1.5">
          {CONDS.map(([k, l]) => {
            const on = slip.cond.includes(k)
            return (
              <Chip
                key={k}
                on={on}
                off={!on && empty({ cond: [...slip.cond, k] })}
                onClick={() => toggle(k)}
              >
                {l}
              </Chip>
            )
          })}
        </div>
      </div>

      <div className={SECTION}>
        <Label>Fighter situation</Label>
        <div className="flex flex-wrap gap-1.5">
          {SITUATIONS.map(([k, l]) => {
            const on = slip.cond.includes(k)
            return (
              <Chip
                key={k}
                on={on}
                off={!on && empty({ cond: [...slip.cond, k] })}
                onClick={() => toggle(k)}
              >
                {l}
              </Chip>
            )
          })}
        </div>
        <p className={HINT}>
          From each fighter&apos;s UFC record before the bout. Every main event is 5 rounds, title
          or not, and title fights lower on the card are 5 rounds too. Moving up or down compares
          this fight&apos;s weight class with their last one. Each one fits fewer than a third of
          the fights, so a few results swing the total a lot.
        </p>
      </div>

      <div className={SECTION}>
        <label className="block max-w-[50%] text-xs text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
          Stake per fight ($)
          <StakeInput stake={slip.stake} onChange={stake => onChange({ stake })} />
        </label>
        <p className={HINT}>
          Up to $1,000, the whole starting bankroll. Once the bankroll can&apos;t cover a stake,
          betting stops.
        </p>
      </div>

      <div className={SECTION}>
        <ResetButton onReset={onReset} disabled={isDefault} />
      </div>
    </div>
  )
}

function ResetButton({ onReset, disabled }: { onReset: () => void; disabled: boolean }) {
  return (
    <button
      type="button"
      onClick={onReset}
      disabled={disabled}
      className="min-h-11 w-full rounded-md border border-[var(--color-border-light)] bg-white text-sm font-semibold enabled:active:border-[var(--color-primary)] disabled:opacity-40 dark:border-[var(--color-border)] dark:bg-[var(--color-bg)]"
    >
      Reset filters
    </button>
  )
}
