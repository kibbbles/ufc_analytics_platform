import { useEffect, useRef, type SVGProps } from 'react'
import { useCalculator } from '@hooks/useCalculator'
import {
  EDGE_THRESHOLD,
  americanToImplied,
  americanToPayout,
  applyTypedOdds,
  ev,
  isNegative,
  magnitude,
  parseOdds,
  toggleSign,
} from '@utils/odds'
import { EMPTY } from '@utils/format'
import { surname } from '@utils/fightSides'

/**
 * The EV calculator for whichever upcoming bout was last picked: a bout's own page
 * picks itself, and every card row on the Upcoming page has a button that picks
 * that bout and opens it. Typed odds are kept per bout (see CalculatorProvider).
 */
export default function OddsCalculator() {
  const { bout, open, setOpen, stake: betStr, setStake: setBetStr, entryFor, setOdds } = useCalculator()
  const containerRef = useRef<HTMLDivElement>(null)

  // Close on click outside
  useEffect(() => {
    if (!open) return
    function handleClick(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClick)
    return () => document.removeEventListener('mousedown', handleClick)
  }, [open, setOpen])

  if (!bout) return null
  const { nameA, nameB, modelProbA, modelProbB } = bout
  const entry = entryFor(bout.fightId)
  const oddsAStr = entry?.a ?? (bout.oddsA == null ? '' : String(bout.oddsA))
  const oddsBStr = entry?.b ?? (bout.oddsB == null ? '' : String(bout.oddsB))
  const setOddsAStr = (v: string) => setOdds(bout, 'a', v)
  const setOddsBStr = (v: string) => setOdds(bout, 'b', v)

  const oddsA = parseOdds(oddsAStr)
  const oddsB = parseOdds(oddsBStr)
  const stake = Math.max(1, parseFloat(betStr) || 100)

  function calcRow(odds: number | null, modelProb: number | null) {
    if (odds == null || modelProb == null) return null
    const implied = americanToImplied(odds)
    const edge = modelProb - implied
    return { implied, edge, ev: ev(modelProb, odds, stake) }
  }

  const rowA = calcRow(oddsA, modelProbA)
  const rowB = calcRow(oddsB, modelProbB)

  const lastA = surname(nameA) || 'A'
  const lastB = surname(nameB) || 'B'

  let verdict: string | null = null
  let verdictGood = false

  if (rowA || rowB) {
    const edgeA = rowA?.edge ?? -Infinity
    const edgeB = rowB?.edge ?? -Infinity
    const best = edgeA >= edgeB ? { name: lastA, edge: edgeA } : { name: lastB, edge: edgeB }

    if (best.edge > EDGE_THRESHOLD) {
      verdict = `Value on ${best.name}`
      verdictGood = true
    } else if (best.edge > 0) {
      verdict = 'Thin edge, use caution'
    } else {
      verdict = 'No edge found'
    }
  }

  return (
    <div ref={containerRef} className="fixed bottom-4 left-4 z-40 flex flex-col items-start">
      {/* ── Expanded panel ── */}
      {open && (
        <div className="mb-2 max-h-[calc(100dvh-6rem)] w-72 overflow-y-auto rounded-xl border border-[var(--color-border)] bg-white dark:bg-[var(--color-surface)] shadow-2xl">
          {/* Header */}
          <div className="flex items-center justify-between border-b border-[var(--color-border)] px-4 py-3">
            <span className="min-w-0">
              <span className="type-label block text-[var(--color-text-muted)]">EV Calculator</span>
              <span className="block truncate text-xs text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
                {lastA} vs {lastB}
              </span>
            </span>
            <button
              onClick={() => setOpen(false)}
              className="-my-3 -mr-3 inline-flex h-11 w-11 items-center justify-center rounded-md text-[var(--color-text-muted)] hover:text-[var(--color-text-primary-light)] active:bg-[var(--color-border-light)] dark:hover:text-[var(--color-text-primary)] dark:active:bg-[var(--color-border)]"
              aria-label="Close"
            >
              <svg
                className="h-4 w-4"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2}
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>

          <div className="space-y-3 px-4 py-3">
            {/* Bet amount */}
            <div className="flex items-center gap-3">
              <span className="shrink-0 text-xs text-[var(--color-text-muted)]">Bet ($)</span>
              <input
                type="number"
                inputMode="decimal"
                value={betStr}
                onChange={e => setBetStr(e.target.value)}
                className="w-full rounded border border-[var(--color-border)] bg-transparent px-2 py-1 text-center text-sm font-mono tabular-nums text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)] focus:border-[var(--color-primary)] focus:outline-none"
                placeholder="100"
              />
            </div>

            {/* Fighter rows */}
            {(
              [
                {
                  label: lastA,
                  oddsStr: oddsAStr,
                  setOdds: setOddsAStr,
                  result: rowA,
                  modelProb: modelProbA,
                  parsedOdds: oddsA,
                },
                {
                  label: lastB,
                  oddsStr: oddsBStr,
                  setOdds: setOddsBStr,
                  result: rowB,
                  modelProb: modelProbB,
                  parsedOdds: oddsB,
                },
              ] as const
            ).map(({ label, oddsStr, setOdds, result, modelProb, parsedOdds }) => (
              <div key={label} className="rounded-lg border border-[var(--color-border)] p-3">
                <div className="mb-2 flex items-center gap-2">
                  <span className="w-20 shrink-0 truncate text-xs font-semibold text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
                    {label}
                  </span>
                  {/* touch-manipulation opts out of any residual double-tap delay.
                      The active: styles are the only feedback a touch device gets,
                      since Tailwind v4 gates hover behind (hover: hover), and they
                      paint on touchdown ahead of the re-render so the tap is
                      acknowledged immediately. Scale sits outside transition-colors
                      so the press reads as instant rather than easing in. */}
                  <button
                    type="button"
                    onClick={() => setOdds(toggleSign(oddsStr))}
                    aria-label={`Toggle ${label} odds sign - currently ${isNegative(oddsStr) ? 'negative' : 'positive'}`}
                    aria-pressed={isNegative(oddsStr)}
                    className="h-11 w-11 shrink-0 touch-manipulation rounded border border-[var(--color-border)] font-mono text-lg font-bold leading-none text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)] transition-colors hover:border-[var(--color-primary)] hover:text-[var(--color-primary)] active:scale-95 active:border-[var(--color-primary)] active:bg-[var(--color-primary)]/10 active:text-[var(--color-primary)] focus:border-[var(--color-primary)] focus:outline-none"
                  >
                    {isNegative(oddsStr) ? '−' : '+'}
                  </button>
                  <input
                    type="text"
                    inputMode="numeric"
                    value={magnitude(oddsStr)}
                    onChange={e => setOdds(applyTypedOdds(e.target.value, oddsStr))}
                    className="h-11 w-full min-w-0 rounded border border-[var(--color-border)] bg-transparent px-2 text-center text-sm font-mono tabular-nums text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)] placeholder:text-[var(--color-text-muted)] focus:border-[var(--color-primary)] focus:outline-none"
                    placeholder="150"
                  />
                </div>

                {result ? (
                  <>
                    <div className="grid grid-cols-3 gap-x-1 text-center">
                      <div>
                        <div className="text-xs text-[var(--color-text-muted)]">Implied</div>
                        <div className="font-mono text-xs tabular-nums">
                          {(result.implied * 100).toFixed(1)}%
                        </div>
                      </div>
                      <div>
                        <div className="text-xs text-[var(--color-text-muted)]">Model</div>
                        <div className="font-mono text-xs tabular-nums">
                          {modelProb != null ? `${(modelProb * 100).toFixed(1)}%` : EMPTY}
                        </div>
                      </div>
                      <div>
                        <div className="text-xs text-[var(--color-text-muted)]">Edge</div>
                        <div
                          className={`font-mono text-xs font-semibold tabular-nums ${
                            result.edge > EDGE_THRESHOLD
                              ? 'text-[var(--color-success-light)] dark:text-[var(--color-success)]'
                              : result.edge > 0
                                ? 'text-yellow-500'
                                : 'text-[var(--color-error-light)] dark:text-[var(--color-error)]'
                          }`}
                        >
                          {result.edge >= 0 ? '+' : ''}
                          {(result.edge * 100).toFixed(1)}%
                        </div>
                      </div>
                    </div>
                    <div className="mt-2 border-t border-[var(--color-border)] pt-2 text-center">
                      <span className="text-xs text-[var(--color-text-muted)]">EV </span>
                      <span
                        className={`font-mono text-sm font-bold tabular-nums ${result.ev > 0 ? 'text-[var(--color-success-light)] dark:text-[var(--color-success)]' : 'text-[var(--color-error-light)] dark:text-[var(--color-error)]'}`}
                      >
                        {result.ev >= 0
                          ? `+$${result.ev.toFixed(2)}`
                          : `-$${Math.abs(result.ev).toFixed(2)}`}
                      </span>
                      <span className="text-xs text-[var(--color-text-muted)]">
                        {' '}
                        on ${stake.toFixed(0)}
                      </span>
                    </div>
                    <div className="text-center text-xs text-[var(--color-text-muted)] mt-1">
                      Collect{' '}
                      <span className="font-mono tabular-nums text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
                        ${(stake + americanToPayout(parsedOdds!, stake)).toFixed(2)}
                      </span>{' '}
                      if correct
                    </div>
                  </>
                ) : (
                  <p className="text-center text-xs text-[var(--color-text-muted)]">
                    Enter odds above
                  </p>
                )}
              </div>
            ))}

            {verdict && (
              <div
                className={`rounded-lg px-3 py-2 text-center text-xs font-semibold ${
                  verdictGood
                    ? 'bg-[var(--color-success)]/10 text-[var(--color-success-light)] dark:text-[var(--color-success)]'
                    : verdict.startsWith('No')
                      ? 'bg-[var(--color-error)]/10 text-[var(--color-error-light)] dark:text-[var(--color-error)]'
                      : 'bg-yellow-500/10 text-yellow-600 dark:text-yellow-400'
                }`}
              >
                {verdict}
              </div>
            )}

            <p className="text-center text-xs text-[var(--color-text-muted)]">
              EV = (model win% × payout) − (model loss% × stake). Positive EV means the model thinks
              Vegas is undervaluing this fighter: you're being paid as if they're less likely to win
              than our model believes.
            </p>
          </div>
        </div>
      )}

      {/* ── Toggle button: calculator icon ── */}
      <button
        onClick={() => setOpen(!open)}
        className="flex h-10 w-10 items-center justify-center rounded-full border border-[var(--color-border)] bg-white dark:bg-[var(--color-surface)] shadow-lg transition-colors hover:border-[var(--color-primary)] text-[var(--color-text-muted)] hover:text-[var(--color-text-primary-light)] dark:hover:text-[var(--color-text-primary)]"
        aria-label="Toggle EV calculator"
      >
        <CalculatorIcon className="h-5 w-5" />
      </button>
    </div>
  )
}

export function CalculatorIcon(props: SVGProps<SVGSVGElement>) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      <rect x="4" y="2" width="16" height="20" rx="2" />
      <rect x="7" y="5" width="10" height="4" rx="1" />
      <circle cx="8" cy="13" r="1" fill="currentColor" stroke="none" />
      <circle cx="12" cy="13" r="1" fill="currentColor" stroke="none" />
      <circle cx="16" cy="13" r="1" fill="currentColor" stroke="none" />
      <circle cx="8" cy="17" r="1" fill="currentColor" stroke="none" />
      <circle cx="12" cy="17" r="1" fill="currentColor" stroke="none" />
      <circle cx="16" cy="17" r="1" fill="currentColor" stroke="none" />
    </svg>
  )
}
