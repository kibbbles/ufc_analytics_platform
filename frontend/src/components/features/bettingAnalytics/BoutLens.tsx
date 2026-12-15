import { useId, useLayoutEffect, useRef, type ReactNode } from 'react'
import type { LiveBoutStatus, LiveResult, UpcomingFight } from '@t/api'
import { useStrategyLens } from '@hooks/useStrategyLens'
import { useUrlState } from '@hooks/useUrlState'
import { oddsLabel, roiLabel } from '@utils/betting'
import {
  LIST_TOP,
  betOutcome,
  boutBet,
  boutChips,
  hasLine,
  listShown,
  missingTraits,
  type Chip,
  type LensEntry,
} from '@utils/strategyLens'
import { BORDER, DOWN, MUTED_TEXT, PRIMARY_TEXT, SECONDARY_TEXT, SURFACE, UP } from './styles'

/** What the live card knows about a bout on fight night. */
export interface BoutLive {
  /** Its section has started, so its prediction, odds and bets are locked. */
  locked: boolean
  status: LiveBoutStatus
  result: LiveResult | null
  /** The viewer has revealed its result. */
  revealed: boolean
}

const dollars = (v: number) => `$${Math.round(Math.abs(v)).toLocaleString('en-US')}`

function ChipButton({
  chip,
  open,
  controls,
  onClick,
  align,
}: {
  chip: Chip
  open: boolean
  controls: string
  onClick: () => void
  align: 'left' | 'right'
}) {
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-controls={controls}
      aria-label={`#${chip.top.rank} ${chip.top.name}${chip.more ? `, and ${chip.more} more` : ''}. Show the strategies betting this bout.`}
      title={chip.top.name}
      onClick={onClick}
      className={`inline-flex min-h-11 max-w-full items-center ${align === 'right' ? 'justify-end' : ''}`}
    >
      <span
        className={`inline-block max-w-full truncate whitespace-nowrap rounded-full border px-2 py-0.5 text-left text-xs font-semibold leading-snug transition-colors ${BORDER} ${SURFACE} ${PRIMARY_TEXT} hover:border-[var(--color-text-muted)] active:border-[var(--color-text-muted)]`}
      >
        <span className="font-mono tabular-nums">#{chip.top.rank}</span> {chip.top.chip}
        {chip.more > 0 && <span className={`font-normal ${SECONDARY_TEXT}`}> +{chip.more}</span>}
      </span>
    </button>
  )
}

function StrategyList({
  id,
  groups,
  total,
  anyBeyondLuck,
  showAll,
  onShowAll,
  onPick,
}: {
  id: string
  groups: { side: 'a' | 'b'; title: string; items: LensEntry[] }[]
  total: number
  /** Over every strategy on the bout, shown or not. */
  anyBeyondLuck: boolean
  showAll: boolean
  /** Shows every strategy, or back to the top LIST_TOP; null when there are no more than that. */
  onShowAll: ((all: boolean) => void) | null
  onPick: (id: string) => void
}) {
  // Collapsing a long list would pull the page up under the reader; keep the
  // button where it was on screen instead.
  const toggleRef = useRef<HTMLButtonElement>(null)
  const anchor = useRef<number | null>(null)
  useLayoutEffect(() => {
    if (anchor.current == null || !toggleRef.current) return
    window.scrollBy(0, toggleRef.current.getBoundingClientRect().top - anchor.current)
    anchor.current = null
  }, [showAll])
  // From sm up, each fighter's strategies sit under that fighter, as the bout row
  // above does: the left fighter's on the left, the right fighter's mirrored on the
  // right, arrows pointing in. A phone stacks them, the left fighter's first.
  const split = groups.length === 2
  return (
    <div
      id={id}
      className={`mt-1.5 overflow-hidden rounded-lg border ${BORDER} bg-[var(--color-bg-light)] dark:bg-[var(--color-bg)]`}
    >
      <div className={split ? 'sm:grid sm:grid-cols-2' : ''}>
        {groups.map(g => {
          const mirror = split && g.side === 'b'
          return (
            <div key={g.side} className={mirror ? `sm:border-l ${BORDER}` : ''}>
              <p
                className={`px-2.5 pt-2 pb-0.5 text-xs font-semibold ${SECONDARY_TEXT} ${mirror ? 'sm:text-right' : ''}`}
              >
                {g.title}
              </p>
              <ul>
                {g.items.map(it => (
                  <li key={it.id}>
                    <button
                      type="button"
                      onClick={() => onPick(it.id)}
                      className={`flex min-h-11 w-full items-center gap-2 border-t px-2.5 py-1 text-left transition-colors ${BORDER} hover:bg-[var(--color-border)]/20 active:bg-[var(--color-border)]/30 ${mirror ? 'sm:flex-row-reverse sm:text-right' : ''}`}
                    >
                      <span
                        className={`w-8 shrink-0 font-mono text-sm tabular-nums ${SECONDARY_TEXT}`}
                      >
                        #{it.rank}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className={`block text-sm font-medium ${PRIMARY_TEXT}`}>
                          {it.name}
                        </span>
                        {/* Nearly every strategy is within normal luck, so only the exception says so; the note below covers the rest. */}
                        <span className={`block text-xs ${SECONDARY_TEXT}`}>
                          <span
                            className="font-mono tabular-nums"
                            title={`${it.wins} won, ${it.bets - it.wins} lost`}
                          >
                            {it.wins}-{it.bets - it.wins}
                          </span>
                          <span className="sr-only"> won-lost</span>
                          {' · '}
                          <span className="whitespace-nowrap">
                            won{' '}
                            <span className="font-mono tabular-nums">
                              {Math.round((it.wins / it.bets) * 100)}%
                            </span>
                          </span>
                          {' · '}
                          <span className="whitespace-nowrap">
                            return{' '}
                            <span className={`font-mono tabular-nums ${it.roi >= 0 ? UP : DOWN}`}>
                              {roiLabel(it.roi)}
                            </span>
                          </span>
                          {it.beyondLuck && (
                            <span className={`whitespace-nowrap font-semibold ${PRIMARY_TEXT}`}>
                              {' '}
                              · Bigger than normal luck
                            </span>
                          )}
                        </span>
                      </span>
                      <svg
                        aria-hidden="true"
                        className={`h-3.5 w-3.5 shrink-0 ${MUTED_TEXT} ${mirror ? 'sm:rotate-180' : ''}`}
                        viewBox="0 0 14 14"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth={1.6}
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      >
                        <path d="M5 3l4 4-4 4" />
                      </svg>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )
        })}
      </div>
      {onShowAll && (
        <button
          ref={toggleRef}
          type="button"
          onClick={() => {
            if (showAll) anchor.current = toggleRef.current?.getBoundingClientRect().top ?? null
            onShowAll(!showAll)
          }}
          className={`flex min-h-11 w-full items-center justify-center border-t px-2.5 text-sm font-semibold transition-colors ${BORDER} ${PRIMARY_TEXT} hover:bg-[var(--color-border)]/20 active:bg-[var(--color-border)]/30`}
        >
          {showAll ? `Show top ${LIST_TOP}` : `Show all ${total}`}
        </button>
      )}
      <p
        className={`border-t px-2.5 py-2 text-xs leading-normal ${BORDER} ${MUTED_TEXT} ${split ? 'sm:text-center' : ''}`}
      >
        Strategies overlap, so how many back a fighter is not evidence.
        {!anyBeyondLuck
          ? ' None of these has beaten normal luck.'
          : ' With 50 strategies, a couple beat normal luck by chance.'}{' '}
        Tap one to see this card through it.
      </p>
    </div>
  )
}

/**
 * The betting part of one bout: in All strategies mode the chips and their
 * list, in single-strategy mode the bet and what it pays. Renders nothing
 * while Betting Analytics is off.
 */
export default function BoutLens({ fight, live }: { fight: UpcomingFight; live?: BoutLive }) {
  const lens = useStrategyLens()
  // The open list and whether it shows every strategy are ?list= and ?all=, so Back and a shared link reopen it.
  const [params, patch] = useUrlState()
  const open = params.get('list') === fight.id
  const showAll = open && params.get('all') === '1'
  const listId = useId()
  if (!lens || !lens.on || lens.status !== 'ready') return null
  const { preset, ranked, setChoice } = lens
  const off = live && (live.status === 'cancelled' || live.status === 'off_card')

  if (!preset) {
    const c = boutChips(fight, ranked)
    if (!c.a && !c.b) {
      return (
        <p className={`relative mt-3 text-xs ${MUTED_TEXT}`}>
          {hasLine(fight)
            ? 'No ranked strategy bets this bout.'
            : 'No line yet: strategies bet once the odds are in.'}
        </p>
      )
    }
    const shown = listShown(c, showAll)
    const total = c.list.a.length + c.list.b.length
    const top = listShown(c, false)
    // Whether the top LIST_TOP leave any out; with each chip's strategy kept, a list of 6 can show whole.
    const capped = top.a.length + top.b.length < total
    const groups = [
      { side: 'a' as const, title: `Backing ${fight.fighter_a_name ?? 'TBA'}`, items: shown.a },
      { side: 'b' as const, title: `Backing ${fight.fighter_b_name ?? 'TBA'}`, items: shown.b },
    ].filter(g => g.items.length)
    const toggle = () => patch({ list: open ? null : fight.id, all: null })
    return (
      // relative: above the row's stretched link, so taps reach the chips.
      <div className="relative">
        <div className="flex justify-between gap-2">
          <span className="min-w-0">
            {c.a && (
              <ChipButton chip={c.a} open={open} controls={listId} onClick={toggle} align="left" />
            )}
          </span>
          <span className="min-w-0 text-right">
            {c.b && (
              <ChipButton chip={c.b} open={open} controls={listId} onClick={toggle} align="right" />
            )}
          </span>
        </div>
        {open && (
          <StrategyList
            id={listId}
            groups={groups}
            total={total}
            anyBeyondLuck={[...c.list.a, ...c.list.b].some(it => it.beyondLuck)}
            showAll={showAll}
            onShowAll={capped ? all => patch({ all: all ? 1 : null }) : null}
            onPick={setChoice}
          />
        )}
      </div>
    )
  }

  const bet = boutBet(fight, preset.strategy)
  if (!bet) {
    return (
      <p className={`relative mt-3 text-xs ${MUTED_TEXT}`}>
        {!hasLine(fight)
          ? 'No bet: no line yet.'
          : missingTraits(fight, preset.strategy)
            ? "No bet: a fighter isn't in the database yet, so this strategy can't judge the bout."
            : 'No bet on this bout.'}
      </p>
    )
  }
  const who = bet.last
  const at = `$${bet.stake} on ${who} at ${oddsLabel(bet.odds)}`
  let line: ReactNode = `$${bet.stake} on ${who} wins ${dollars(bet.toWin)}`
  if (off) line = `${at}: the bout is off, so no bet.`
  else if (live?.status === 'final' && live.result) {
    if (!live.revealed) line = `${at} · result hidden`
    else {
      const o = betOutcome(bet, live.result)
      line = !o ? (
        at
      ) : o.kind === 'push' ? (
        `${at}: stake returned (${live.result.outcome === 'draw' ? 'draw' : 'no contest'})`
      ) : (
        <>
          {at}:{' '}
          <b className={o.kind === 'won' ? UP : DOWN}>
            {o.kind === 'won' ? `won ${dollars(o.amount)}` : `lost ${dollars(o.amount)}`}
          </b>
        </>
      )
    }
  } else if (live?.locked) line = `${at}, locked`
  return (
    <p
      className={`relative mt-3 text-xs ${SECONDARY_TEXT} ${bet.side === 'a' ? 'text-left' : 'text-right'}`}
    >
      {line}
    </p>
  )
}
