import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useApi } from '@hooks/useApi'
import { analyticsService } from '@services/analyticsService'
import { StrategyTicker } from '@components/features/StrategyTicker'
import StrategySlip, { type Slip } from '@components/features/StrategySlip'
import BankrollChart from '@components/features/BankrollChart'
import { BetList, UpsetList } from '@components/features/BettingLists'
import {
  AXES, CONV, DEFAULT_STAKE, DEFAULT_STRATEGY, EDGE, PCT, PRESETS, SMALL_SAMPLE, START, affordable, calibrate,
  condLabel, confidenceBand, isFull, modelPoints, pctText, rangeText, money, rankPresets, roiLabel, runStrategy, sideLabel, strategyStats, upsets,
  vegasPoints, type CalBucket,
} from '@utils/betting'
import type { BettingPick } from '@t/api'

const TABS = [
  { id: 'build', label: 'Build a strategy' },
  { id: 'board', label: 'Ranked strategies' },
  { id: 'calibration', label: 'Calibration' },
  { id: 'upsets', label: 'Upsets' },
] as const
type TabId = (typeof TABS)[number]['id']

const RANGES = [['1M', 30], ['3M', 91], ['6M', 182], ['All', null]] as const
type RangeId = (typeof RANGES)[number][0]
const RANGE_WORDS: Record<RangeId, string> = { '1M': 'month', '3M': '3 months', '6M': '6 months', All: '' }
/** Slip changes that pick different fights redraw the line; sliders and the stake reshape it in place. */
const REDRAW: (keyof Slip)[] = ['sides', 'cond', 'axes', 'wc']
const FRESH_SLIP = (): Slip => ({ ...DEFAULT_STRATEGY, wc: '', stake: DEFAULT_STAKE })
/** The site header is sticky and 56px tall (h-14); the summary bar pins just under it. */
const HEADER_PX = 56

const lower = (t: string) => t[0].toLowerCase() + t.slice(1) // keeps "KO" and "UFC" in capitals

/** Everything the slip narrows beyond who it backs, for the summary line. */
function slipDetails(slip: Slip): string[] {
  const out: string[] = []
  if (!isFull(slip.conv, CONV)) out.push('conviction ' + rangeText(slip.conv, CONV, false))
  if (!isFull(slip.edge, EDGE)) out.push('edge ' + rangeText(slip.edge, EDGE, true))
  if (slip.wc) out.push(slip.wc)
  if (slip.axes.length === 1) {
    const ax = lower(AXES.find((a) => a[0] === slip.axes[0])![1])
    const ranks = [!isFull(slip.mine, PCT) && 'yours ' + pctText(slip.mine), !isFull(slip.opp, PCT) && 'opponent ' + pctText(slip.opp)].filter(Boolean)
    out.push(ranks.length ? `${ax} (${ranks.join(', ')})` : ax)
  }
  if (slip.axes.length > 1) out.push(`${slip.axes.length} skills${slip.lead ? `, over ${slip.lead} pts each` : ''}`)
  for (const k of slip.cond) out.push(lower(condLabel(k)))
  if (slip.stake !== DEFAULT_STAKE) out.push(`$${slip.stake.toLocaleString('en-US')} a bet`)
  return out
}

const isDefaultSlip = (slip: Slip) =>
  slip.sides.length === 1 && slip.sides[0] === 'fav' && isFull(slip.conv, CONV) && isFull(slip.edge, EDGE) &&
  !slip.axes.length && !slip.cond.length && !slip.wc && isFull(slip.mine, PCT) && isFull(slip.opp, PCT) &&
  slip.stake === DEFAULT_STAKE

const UP = 'text-[var(--color-success-light)] dark:text-[var(--color-success)]'
const DOWN = 'text-[var(--color-error-light)] dark:text-[var(--color-error)]'
const SUB = 'text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]'
const STRONG = 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
const BORDER = 'border-[var(--color-border-light)] dark:border-[var(--color-border)]'
const PANEL = `rounded-xl border ${BORDER} bg-[var(--color-surface-light)] dark:bg-[var(--color-surface)]`
const SKELETON = 'animate-pulse bg-[var(--color-border-light)] dark:bg-[var(--color-border)]'

const shortDate = (d: string, year = false) =>
  new Date(d + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', ...(year && { year: 'numeric' }) })

export default function BettingInsightsPage() {
  const { data, loading, error } = useApi(() => analyticsService.getBettingPicks(), [])

  if (loading) {
    return (
      <div className="mx-auto max-w-6xl">
        <div className={`mb-4 h-8 w-64 rounded ${SKELETON}`} />
        <div className={`h-11 rounded ${SKELETON}`} />
        <div className={`mt-4 h-96 rounded-xl ${SKELETON}`} />
      </div>
    )
  }
  if (error || !data) {
    return <p className="mx-auto max-w-6xl py-8 text-[var(--color-text-muted)]">Failed to load betting insights. Try refreshing.</p>
  }
  if (!data.picks.length) {
    return <p className="mx-auto max-w-6xl py-8 text-[var(--color-text-muted)]">No settled live picks with odds yet.</p>
  }
  return <Insights picks={data.picks} />
}

function Insights({ picks }: { picks: BettingPick[] }) {
  const [params, setParams] = useSearchParams()
  const asked = params.get('tab')
  const tab: TabId = TABS.find((t) => t.id === asked)?.id ?? 'build'
  const setTab = (t: TabId) =>
    setParams((p) => {
      const n = new URLSearchParams(p)
      if (t === 'build') n.delete('tab')
      else n.set('tab', t)
      return n
    }, { replace: true })
  // On a phone the tabs scroll sideways; keep the selected one in view.
  const tabList = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = tabList.current?.querySelector<HTMLElement>('[aria-selected="true"]')
    const list = tabList.current
    if (el && list) list.scrollLeft = Math.max(0, el.offsetLeft - list.offsetLeft - 16)
  }, [tab])
  // Fade whichever edge has more tabs past it, so a phone viewer can tell the row scrolls.
  const [more, setMore] = useState({ l: false, r: false })
  useEffect(() => {
    const list = tabList.current
    if (!list) return
    const edges = () => {
      const l = list.scrollLeft > 1, r = list.scrollLeft < list.scrollWidth - list.clientWidth - 1
      setMore((m) => (m.l === l && m.r === r ? m : { l, r }))
    }
    edges()
    list.addEventListener('scroll', edges, { passive: true })
    const ro = new ResizeObserver(edges)
    ro.observe(list)
    return () => { list.removeEventListener('scroll', edges); ro.disconnect() }
  }, [])
  const fade = more.l && more.r
    ? 'linear-gradient(to right, transparent, #000 20%, #000 80%, transparent)'
    : more.r ? 'linear-gradient(to right, #000 80%, transparent)'
    : more.l ? 'linear-gradient(to left, #000 80%, transparent)' : undefined

  const [slip, setSlip] = useState<Slip>(FRESH_SLIP)
  // On a phone the slip is a bottom sheet behind "Edit strategy".
  const [sheetOpen, setSheetOpen] = useState(false)
  const closeSheet = useCallback(() => setSheetOpen(false), [])
  // The summary bar's height, so the pinned result sits just under it on wide screens.
  const summaryBar = useRef<HTMLDivElement>(null)
  const [summaryPx, setSummaryPx] = useState(60)
  useEffect(() => {
    const el = summaryBar.current
    if (!el) return
    const ro = new ResizeObserver(() => setSummaryPx(el.offsetHeight))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const [range, setRange] = useState<RangeId>('All')
  const [drawKey, setDrawKey] = useState(0)
  const redraw = () => setDrawKey((k) => k + 1)

  const ranked = useMemo(() => rankPresets(picks), [picks])
  const weightClasses = useMemo(
    () => [...new Set(picks.map((f) => f.weight_class).filter((w): w is string => !!w))].sort(),
    [picks],
  )
  const first = picks[0].event_date
  const pickems = picks.filter((f) => f.odds_a === f.odds_b).length
  const last = picks[picks.length - 1].event_date

  const since = useMemo(() => {
    const days = RANGES.find((r) => r[0] === range)?.[1]
    if (days == null) return null
    const d = new Date(last + 'T00:00:00')
    d.setDate(d.getDate() - days)
    return d.toISOString().slice(0, 10)
  }, [range, last])

  const all = useMemo(
    () => runStrategy(picks, slip, { stake: slip.stake, weightClass: slip.wc, since }),
    [picks, slip, since],
  )
  // Once the bankroll can't cover a stake, betting stops.
  const bets = useMemo(() => affordable(all, slip.stake), [all, slip.stake])
  const unbet = all.length - bets.length
  const band = useMemo(() => confidenceBand(bets, slip.stake), [bets, slip.stake])
  const s = strategyStats(bets, slip.stake, START)
  // How many fights the slip would bet with a change; the slip greys out choices that leave none.
  const count = useCallback(
    (next: Partial<Slip>) =>
      runStrategy(picks, { ...slip, ...next }, { stake: slip.stake, weightClass: next.wc ?? slip.wc, since }).length,
    [picks, slip, since],
  )
  const isDefault = isDefaultSlip(slip)

  const change = (next: Partial<Slip>) => {
    setSlip((cur) => ({ ...cur, ...next }))
    if (REDRAW.some((k) => k in next)) redraw()
  }
  const reset = () => {
    setSlip(FRESH_SLIP())
    redraw()
  }
  const load = (name: string) => {
    const preset = PRESETS.find((p) => p[0] === name)
    if (!preset) return
    setSlip((cur) => ({ ...preset[1], wc: '', stake: cur.stake }))
    redraw()
    setTab('build')
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const diff = s.profit - s.favProfit
  const firstMonth = new Date(first + 'T00:00:00').toLocaleDateString('en-US', { month: 'long', year: 'numeric' })
  const details = [...slipDetails(slip), `${s.bets} ${s.bets === 1 ? 'bet' : 'bets'}`]

  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="type-page-title">What if you&apos;d bet it every fight?</h1>
      <p className={`mt-1.5 max-w-[72ch] ${SUB}`}>
        Pick who to back, set how sure the model has to be, match up fighter styles, and watch what $1,000 would have done.
        Tap any strategy in the ribbon to load it, or any bet to open that fight.
      </p>
      <p className="mt-1 text-xs text-[var(--color-text-muted)]">
        Real results from the {picks.length} live picks with odds, {shortDate(first)} to {shortDate(last, true)}. Never a
        backfilled pick.
        {pickems > 0 &&
          ` ${pickems} ${pickems === 1 ? "was a pick'em" : "were pick'ems"}, with the same odds on both fighters, so the Vegas pick and underdog skip ${pickems === 1 ? 'it' : 'them'}.`}
      </p>

      <div className="mt-5">
        <StrategyTicker ranked={ranked.filter((r) => r.bets >= SMALL_SAMPLE)} onSelect={load} />
      </div>

      <div
        ref={tabList}
        role="tablist"
        style={fade ? { maskImage: fade, WebkitMaskImage: fade } : undefined}
        className={`mt-3.5 flex gap-1 overflow-x-auto border-b ${BORDER} [scrollbar-width:none]`}
      >
        {TABS.map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`-mb-px min-h-11 shrink-0 whitespace-nowrap border-b-2 px-3.5 text-sm font-semibold transition-colors ${
              tab === t.id
                ? `border-[var(--color-primary)] ${STRONG}`
                : `border-transparent ${SUB} hover:text-[var(--color-text-primary-light)] dark:hover:text-[var(--color-text-primary)]`
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="pt-4 pb-12">
        {tab === 'build' && (
          <>
            {/* What the strategy is, pinned under the site header while scrolling. */}
            <div
              ref={summaryBar}
              className={`sticky top-14 z-30 -mx-4 mb-3 flex items-center justify-between gap-2.5 border-b ${BORDER} bg-[var(--color-bg-light)] px-4 py-2.5 dark:bg-[var(--color-bg)] md:mx-0 md:px-0`}
            >
              <p className={`min-w-0 text-[13px] leading-snug md:text-sm ${SUB}`}>
                Backing <b className={STRONG}>{slip.sides.map(sideLabel).join(' + ')}</b>
                <span className="block md:inline md:before:content-['_·_']">{details.join(' · ')}</span>
              </p>
              <div className="flex shrink-0 items-center gap-1">
                {!isDefault && (
                  <button
                    type="button"
                    onClick={reset}
                    className={`min-h-11 rounded-md px-2.5 text-sm font-semibold ${SUB} active:bg-[var(--color-border-light)] dark:active:bg-[var(--color-border)]`}
                  >
                    Reset
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setSheetOpen(true)}
                  aria-controls="strategy-slip"
                  aria-expanded={sheetOpen}
                  className="min-h-11 rounded-md bg-[var(--color-primary)] px-3.5 text-sm font-semibold text-white active:scale-[0.97] md:hidden"
                >
                  Edit strategy
                </button>
              </div>
            </div>
            {sheetOpen && <div className="fixed inset-0 z-[55] bg-black/50 md:hidden" onClick={closeSheet} aria-hidden="true" />}
            <div className="grid items-start gap-x-5 gap-y-3 md:grid-cols-[minmax(0,350px)_minmax(0,1fr)]">
              <StrategySlip
                slip={slip}
                onChange={change}
                onReset={reset}
                isDefault={isDefault}
                count={count}
                picks={picks}
                weightClasses={weightClasses}
                betCount={s.bets}
                profit={s.profit}
                open={sheetOpen}
                onClose={closeSheet}
              />
              {/* Beside the slip and tall enough to fit: the result stays in view while the slip scrolls. */}
              <div
                className={`${PANEL} p-4 md:[@media(min-height:720px)]:sticky`}
                style={{ top: HEADER_PX + summaryPx + 12 }}
              >
                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <p className={`mb-1 text-xs ${SUB}`}>
                      {range === 'All' || !since
                        ? `Bankroll, starting with $1,000 in ${firstMonth}`
                        : `Last ${RANGE_WORDS[range]}: a fresh $1,000 starting ${shortDate(since, true)}`}
                    </p>
                    <p className={`font-mono text-[clamp(2.125rem,5vw,3rem)] font-bold leading-none tabular-nums ${s.profit >= 0 ? UP : DOWN}`}>
                      {money(START + s.profit)}
                    </p>
                  </div>
                  <div className={`inline-flex overflow-hidden rounded-md border ${BORDER}`}>
                    {RANGES.map(([r]) => (
                      <button
                        key={r}
                        type="button"
                        aria-pressed={range === r}
                        onClick={() => { setRange(r); redraw() }}
                        className={`min-h-11 min-w-11 px-2.5 text-xs font-semibold ${
                          range === r
                            ? 'bg-[var(--color-text-primary-light)] text-white dark:bg-[var(--color-text-primary)] dark:text-[var(--color-bg)]'
                            : `bg-white dark:bg-[var(--color-bg)] ${SUB}`
                        }`}
                      >
                        {r}
                      </button>
                    ))}
                  </div>
                </div>
                <BankrollChart bets={bets} start={START} drawKey={drawKey} band={band} />
                <div className={`mt-1.5 flex flex-wrap gap-4 text-xs ${SUB}`}>
                  <span>
                    {/* Same colour as the line: green when it ends at or above the start, red below. */}
                    <i
                      className={`mr-1.5 inline-block h-[3px] w-[18px] rounded-sm align-middle ${
                        s.profit >= 0
                          ? 'bg-[var(--color-success-light)] dark:bg-[var(--color-success)]'
                          : 'bg-[var(--color-error-light)] dark:bg-[var(--color-error)]'
                      }`}
                    />
                    Your strategy
                  </span>
                  <span>
                    <i className="mr-1.5 inline-block h-0.5 w-[18px] rounded-sm bg-[var(--color-text-muted)] align-middle" />
                    Always the Vegas pick, same fights
                  </span>
                  <span>
                    <i className="mr-1.5 inline-block h-2.5 w-[18px] rounded-sm bg-[var(--color-text-muted)] align-middle opacity-30" />
                    90% confidence interval
                  </span>
                </div>
                <dl className={`mt-3.5 grid grid-cols-2 gap-px overflow-hidden rounded-lg border ${BORDER} bg-[var(--color-border-light)] dark:bg-[var(--color-border)] sm:grid-cols-3`}>
                  {([
                    ['Record', `${s.wins}-${s.bets - s.wins}`, 0],
                    ['Profit', money(s.profit, true), s.profit],
                    ['Return', s.bets ? roiLabel(s.roi) : '-', s.roi],
                    ['Biggest win', money(s.biggestWin, true), s.biggestWin],
                    ['Worst skid', money(s.worstSkid), s.worstSkid],
                    ['Vegas pick, same fights', money(s.favProfit, true), s.favProfit],
                  ] as const).map(([k, v, sign]) => (
                    <div key={k} className="bg-[var(--color-surface-light)] px-3 py-2.5 dark:bg-[var(--color-surface)]">
                      <dt className={`text-xs ${SUB}`}>{k}</dt>
                      <dd className={`font-mono text-lg font-bold tabular-nums ${sign > 0 ? UP : sign < 0 ? DOWN : ''}`}>{v}</dd>
                    </div>
                  ))}
                </dl>
                {unbet > 0 && s.bets > 0 && (
                  <p className="mt-2.5 rounded-lg border border-[var(--color-error-light)] px-3 py-2.5 text-sm dark:border-[var(--color-error)]">
                    <b>Out of money</b> on {shortDate(bets.at(-1)!.f.event_date)} after {s.bets} bets. The bankroll couldn&apos;t
                    cover a ${slip.stake.toLocaleString('en-US')} stake, so the last {unbet} {unbet === 1 ? 'fight' : 'fights'} went unbet.
                  </p>
                )}
                {s.bets > 0 && (
                  <p className="mt-2 text-xs text-[var(--color-text-muted)]">
                    90% confidence interval: where 90% of bankrolls end up if each of these bets wins only as often as its
                    odds say. A line above the shaded area did better than chance explains; inside it, the result could be chance.
                  </p>
                )}
                {s.bets > 0 && (
                  <p className={`mt-3 text-sm ${SUB}`}>
                    {s.bets >= SMALL_SAMPLE && Math.abs(diff) < 0.5 ? (
                      <>
                        Same result as betting the Vegas pick on these fights. Over {s.bets} bets, luck alone can swing profit by about{' '}
                        <b className={STRONG}>{money(s.luck)}</b>, so{' '}
                        {Math.abs(s.profit) > s.luck ? 'this is bigger than normal luck.' : 'this could still be luck.'}
                      </>
                    ) : s.bets < SMALL_SAMPLE ? (
                      <>
                        Only <b className={STRONG}>{s.bets} bets</b>. Too few to tell a good strategy from a lucky streak.
                      </>
                    ) : (
                      <>
                        {diff >= 0 ? 'Beat' : 'Trailed'} the Vegas pick on the same fights by{' '}
                        <b className={STRONG}>{money(Math.abs(diff))}</b>. Over {s.bets} bets, luck alone can swing profit by
                        about <b className={STRONG}>{money(s.luck)}</b>, so{' '}
                        {Math.abs(s.profit) > s.luck ? 'this is bigger than normal luck.' : 'this could still be luck.'}
                      </>
                    )}
                  </p>
                )}
                {s.bets > 0 && slip.axes.length > 1 && (
                  <p className="mt-1.5 text-xs text-[var(--color-text-muted)]">
                    Combining skills makes it easy to find one that looks good by chance. Treat this as a lead, not proof.
                  </p>
                )}
              </div>
            </div>
            <BetList bets={bets} />
          </>
        )}

        {tab === 'board' && (
          <>
            <p className={`mb-2.5 text-sm ${SUB}`}>
              {PRESETS.length} common strategies, chosen before looking at any results, not every combination. Each runs over all{' '}
              {picks.length} fights at ${DEFAULT_STAKE} a bet from $1,000, best return first, and stops betting if it runs out of
              money. Only strategies with {SMALL_SAMPLE}+ bets are ranked. With this many, a few land near the top by luck alone.
              Tap a strategy to open it in the builder.
            </p>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-sm">
                <thead>
                  <tr className={`border-b ${BORDER} text-xs ${SUB}`}>
                    <th className="px-1 py-2 text-left font-semibold sm:px-2">Strategy</th>
                    <th className="px-1 py-2 text-right font-semibold sm:px-2">Bets</th>
                    <th className="hidden px-2 py-2 text-right font-semibold sm:table-cell">Record</th>
                    <th className="px-1 py-2 text-right font-semibold sm:px-2">Profit</th>
                    <th className="px-1 py-2 text-right font-semibold sm:px-2">Return</th>
                  </tr>
                </thead>
                <tbody>
                  {ranked.map((r, i) => (
                    <Fragment key={r.name}>
                      {r.bets < SMALL_SAMPLE && (i === 0 || ranked[i - 1].bets >= SMALL_SAMPLE) && (
                        <tr>
                          <th colSpan={5} scope="colgroup" className={`px-1 pt-6 pb-2 text-left text-xs font-semibold sm:px-2 border-b ${BORDER} ${SUB}`}>
                            Fewer than {SMALL_SAMPLE} bets: too few to rank, by return
                          </th>
                        </tr>
                      )}
                      <tr className={`border-b ${BORDER}`}>
                        <td className="text-left">
                          <button
                            type="button"
                            onClick={() => load(r.name)}
                            className="min-h-11 w-full px-1 py-2 text-left hover:underline active:underline sm:px-2"
                          >
                            {r.name}
                          </button>
                        </td>
                        <td className="px-1 py-2 text-right font-mono tabular-nums sm:px-2">{r.bets}</td>
                        <td className="hidden px-2 py-2 text-right font-mono tabular-nums sm:table-cell">{r.wins}-{r.bets - r.wins}</td>
                        <td className={`px-1 py-2 text-right font-mono tabular-nums sm:px-2 ${r.profit >= 0 ? UP : DOWN}`}>{money(r.profit, true)}</td>
                        <td className={`px-1 py-2 text-right font-mono tabular-nums sm:px-2 ${r.roi >= 0 ? UP : DOWN}`}>{roiLabel(r.roi)}</td>
                      </tr>
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2.5 text-xs text-[var(--color-text-muted)]">
              With a few hundred bets, the top spot changes often. Each strategy&apos;s verdict in the builder says whether
              it&apos;s beyond normal luck.
            </p>
          </>
        )}

        {tab === 'calibration' && (
          <div className="grid gap-5 md:grid-cols-2">
            <CalibrationCard
              title="Vegas: how often the favorite wins"
              hint="Grey: the chance the odds gave. Color: how often it happened."
              buckets={calibrate(vegasPoints(picks))}
            />
            <CalibrationCard
              title="Model: how often its pick wins"
              hint="Grey: the model's chance. Color: how often it happened."
              buckets={calibrate(modelPoints(picks))}
            />
          </div>
        )}

        {tab === 'upsets' && <UpsetList upsets={upsets(picks)} />}
      </div>
    </div>
  )
}

function CalibrationCard({ title, hint, buckets }: { title: string; hint: string; buckets: CalBucket[] }) {
  return (
    <div className={`${PANEL} p-4`}>
      <h2 className="text-md font-semibold">{title}</h2>
      <p className="mt-0.5 text-xs text-[var(--color-text-muted)]">{hint}</p>
      {buckets.map((b) => (
        <div key={b.label} className="mt-2 grid grid-cols-[4.5em_minmax(0,1fr)_3.6em] items-center gap-2 text-xs">
          <span className="font-mono tabular-nums">{b.label}</span>
          <div
            className="relative h-[22px] rounded bg-white dark:bg-[var(--color-bg)]"
            role="img"
            aria-label={`Expected ${Math.round(b.expected * 100)}%, happened ${Math.round(b.actual * 100)}% of ${b.fights} fights`}
          >
            <i className="absolute left-0 top-[3px] h-[7px] rounded-sm bg-[var(--color-text-muted)]" style={{ width: `${b.expected * 100}%` }} />
            <i
              className={`absolute left-0 top-3 h-[7px] rounded-sm ${b.actual >= b.expected ? 'bg-[var(--color-success-light)] dark:bg-[var(--color-success)]' : 'bg-[var(--color-error-light)] dark:bg-[var(--color-error)]'}`}
              style={{ width: `${b.actual * 100}%` }}
            />
          </div>
          <span className="font-mono tabular-nums">
            {Math.round(b.actual * 100)}% <span className="text-[var(--color-text-muted)]">{b.fights}</span>
          </span>
        </div>
      ))}
      <p className="mt-2 text-xs text-[var(--color-text-muted)]">Last column: how often it won, then the number of fights.</p>
    </div>
  )
}
