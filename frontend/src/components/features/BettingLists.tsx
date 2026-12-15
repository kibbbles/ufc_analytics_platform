import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { Badge, Pagination } from '@components/common'
import { formatDate, formatPct } from '@utils/format'
import { parsePageParam } from '@utils/pagination'
import { useThrottledUrlWrite, useUrlState } from '@hooks/useUrlState'
import { money, oddsLabel, payout, type Bet } from '@utils/betting'
import type { BettingPick } from '@t/api'
import { sideSurname } from '@utils/fightSides'
import ResultCard, { RESULT_EMPHASIS } from './ResultCard'

const UP = 'text-[var(--color-success-light)] dark:text-[var(--color-success)]'
const DOWN = 'text-[var(--color-error-light)] dark:text-[var(--color-error)]'
const FIELD =
  'rounded-md border border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-white dark:bg-[var(--color-surface)] px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[var(--color-primary)]'

// Last names keep the Vegas row on one line at phone width.

/** The home page's fight search card for a pick, with one extra row. */
function PickCard({
  f,
  ok,
  label,
  value,
}: {
  f: BettingPick
  ok: boolean
  label: string
  value: ReactNode
}) {
  const pick =
    f.model_picked_a == null ? null : f.model_picked_a ? f.fighter_a_name : f.fighter_b_name
  return (
    <ResultCard
      to={`/past-predictions/fights/${f.fight_id}`}
      mark={ok ? '✓' : '✗'}
      markClass={ok ? UP : DOWN}
      title={`${f.fighter_a_name ?? '-'} vs ${f.fighter_b_name ?? '-'}`}
      meta={[f.event_name, formatDate(f.event_date), f.weight_class].filter(Boolean).join(' · ')}
      badges={
        (f.is_title_fight || f.is_bmf || f.is_main_event) && (
          <>
            {f.is_title_fight && (
              <Badge variant="warning" className="shrink-0">
                {f.is_interim_title ? 'Interim' : 'Title'}
              </Badge>
            )}
            {f.is_bmf && (
              <Badge variant="warning" className="shrink-0">
                BMF
              </Badge>
            )}
            {f.is_main_event && <Badge className="shrink-0">Main event</Badge>}
          </>
        )
      }
      rows={[
        {
          label: 'Predicted',
          value: (
            <span className={f.model_picked_a === f.a_won ? RESULT_EMPHASIS : ''}>
              {pick ?? '-'}
            </span>
          ),
        },
        {
          label: 'Actual',
          value: (
            <>
              <span className={RESULT_EMPHASIS}>
                {f.a_won ? f.fighter_a_name : f.fighter_b_name}
              </span>
              {f.actual_method && <span> via {f.actual_method}</span>}
            </>
          ),
        },
        {
          label: 'Conviction',
          value: (
            <span className={`font-mono font-semibold tabular-nums ${RESULT_EMPHASIS}`}>
              {formatPct(f.conviction)}
            </span>
          ),
        },
        {
          label: 'Vegas',
          value: (
            <span>
              {sideSurname(f, 'a')}{' '}
              <span className="font-mono tabular-nums">{oddsLabel(f.odds_a)}</span>
              <span className="mx-1 text-[var(--color-text-muted)]">/</span>
              {sideSurname(f, 'b')}{' '}
              <span className="font-mono tabular-nums">{oddsLabel(f.odds_b)}</span>
            </span>
          ),
        },
        { label, value },
      ]}
    />
  )
}

/** Fighter Lookup's pager, plus scrolling back up to the list's heading when it is off screen. */
function Pager({
  page,
  total,
  onPage,
  top,
}: {
  page: number
  total: number
  onPage: (p: number) => void
  top: RefObject<HTMLElement | null>
}) {
  const go = (p: number) => {
    onPage(p)
    const h = top.current
    if (h && h.getBoundingClientRect().top < 0) h.scrollIntoView({ block: 'start' })
  }
  return (
    <Pagination
      page={page}
      totalPages={total}
      onPrev={() => go(page - 1)}
      onNext={() => go(page + 1)}
      onPageChange={go}
    />
  )
}

const BET_PAGE = 7 // the bets sit under the chart, so they page shorter than other lists
const PAGE = 20

/**
 * The strategy's bets, newest first, as fight search cards: a fighter search,
 * a year filter and Fighter Lookup's pager. One page shows everything.
 *
 * The search, year and page are ?bq=, ?byear= and ?bpage=, so Back from a
 * fight returns to the same page of bets.
 */
export function BetList({ bets }: { bets: Bet[] }) {
  const [params, patch] = useUrlState()
  const [q, setQ] = useState(() => params.get('bq') ?? '')
  useThrottledUrlWrite(patch, { bq: q })
  const year = params.get('byear') ?? ''
  const page = parsePageParam(params.get('bpage'))
  const setPage = (p: number) => patch({ bpage: p > 1 ? p : null })
  const head = useRef<HTMLHeadingElement>(null)
  // A new strategy starts the list again at page 1, keeping the search and year.
  const seen = useRef(bets)
  useEffect(() => {
    if (seen.current === bets) return
    seen.current = bets
    patch({ bpage: null })
  }, [bets, patch])

  const years = [...new Set(bets.map(b => b.f.event_date.slice(0, 4)))].sort().reverse()
  const needle = q.trim().toLowerCase()
  const shown = bets
    .slice()
    .reverse()
    .filter(
      b =>
        (!year || b.f.event_date.startsWith(year)) &&
        (!needle || `${b.f.fighter_a_name} ${b.f.fighter_b_name}`.toLowerCase().includes(needle)),
    )
  const pages = Math.max(1, Math.ceil(shown.length / BET_PAGE))
  const at = Math.min(page, pages)

  return (
    <section className="mt-8">
      <h2 ref={head} className="type-section-title scroll-mt-20">
        The bets it would have made
      </h2>
      <p className="mt-1 text-sm text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
        Every past fight this strategy would have bet on, newest first. Tap one to open the fight.
      </p>
      <div className="mt-3 mb-3 flex flex-wrap gap-2">
        <div className="relative flex-1 min-w-[160px]">
          <input
            type="text"
            placeholder="Search fighter name…"
            value={q}
            onChange={e => {
              setQ(e.target.value)
              setPage(1)
            }}
            aria-label="Search by fighter name"
            autoComplete="off"
            className={`w-full pr-11 ${FIELD}`}
          />
          {q && (
            <button
              type="button"
              onClick={() => {
                setQ('')
                setPage(1)
              }}
              aria-label="Clear search"
              className="absolute right-0 top-1/2 flex h-11 w-11 -translate-y-1/2 items-center justify-center text-lg leading-none text-[var(--color-text-muted)] hover:text-[var(--color-text-primary-light)] dark:hover:text-[var(--color-text-primary)]"
            >
              ×
            </button>
          )}
        </div>
        <select
          value={year}
          onChange={e => patch({ byear: e.target.value, bpage: null })}
          aria-label="Filter by year"
          className={FIELD}
        >
          <option value="">All years</option>
          {years.map(y => (
            <option key={y} value={y}>
              {y}
            </option>
          ))}
        </select>
      </div>
      {shown.length > 0 && (
        <p className="mb-2.5 text-xs text-[var(--color-text-muted)]">
          {shown.length} {shown.length === 1 ? 'bet' : 'bets'}
          {needle || year ? ' matching filters' : ''}
        </p>
      )}
      {shown.length ? (
        <div className="space-y-2">
          {shown.slice((at - 1) * BET_PAGE, at * BET_PAGE).map(b => (
            <PickCard
              key={b.f.fight_id}
              f={b.f}
              ok={b.win}
              label="Bet"
              value={
                <>
                  <span className={RESULT_EMPHASIS}>
                    {b.a ? b.f.fighter_a_name : b.f.fighter_b_name} {oddsLabel(b.odds)}
                  </span>{' '}
                  <span className={`font-mono font-semibold tabular-nums ${b.win ? UP : DOWN}`}>
                    {money(b.pl, true)}
                  </span>
                </>
              }
            />
          ))}
        </div>
      ) : (
        <p className="py-8 text-center text-sm text-[var(--color-text-muted)]">
          {bets.length ? 'No bets match your filter.' : 'No bets.'}
        </p>
      )}
      <Pager page={at} total={pages} onPage={setPage} top={head} />
    </section>
  )
}

/** Every underdog who won, longest odds first. The mark says whether the model had picked them. */
export function UpsetList({ upsets }: { upsets: { f: BettingPick; odds: number }[] }) {
  // ?upage=, so Back from a fight returns to the same page.
  const [params, patch] = useUrlState()
  const page = parsePageParam(params.get('upage'))
  const setPage = (p: number) => patch({ upage: p > 1 ? p : null })
  const head = useRef<HTMLParagraphElement>(null)
  const pages = Math.max(1, Math.ceil(upsets.length / PAGE))
  const at = Math.min(page, pages)
  return (
    <div>
      <p
        ref={head}
        className="scroll-mt-20 text-sm text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]"
      >
        {upsets.length} underdogs who won, longest odds first. The mark shows whether the model had
        picked them.
      </p>
      <div className="mt-3 space-y-2">
        {upsets.slice((at - 1) * PAGE, at * PAGE).map(({ f, odds }) => (
          <PickCard
            key={f.fight_id}
            f={f}
            ok={f.model_picked_a === f.a_won}
            label="Paid"
            value={
              <>
                <span className={RESULT_EMPHASIS}>
                  {f.a_won ? f.fighter_a_name : f.fighter_b_name} {oddsLabel(odds)}
                </span>{' '}
                <span className={`font-mono font-semibold tabular-nums ${UP}`}>
                  {money(payout(odds) * 100, true)}
                </span>{' '}
                on $100
              </>
            }
          />
        ))}
      </div>
      <Pager page={at} total={pages} onPage={setPage} top={head} />
    </div>
  )
}
