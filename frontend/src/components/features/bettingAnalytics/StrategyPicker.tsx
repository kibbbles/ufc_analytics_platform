import { Link } from 'react-router-dom'
import type { UpcomingFight } from '@t/api'
import { useStrategyLens } from '@hooks/useStrategyLens'
import { roiLabel } from '@utils/betting'
import { boutSide, strategyRecord } from '@utils/strategyLens'
import { BORDER, DOWN, MUTED_TEXT, PRIMARY_TEXT, SECONDARY_TEXT, SURFACE, UP } from './styles'

const shortDate = (d: string) =>
  new Date(d + 'T00:00:00').toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })

interface Props {
  fights: UpcomingFight[]
  /** On fight night, once any section has started: its picks are locked. */
  anyLocked?: boolean
}

/**
 * The strategy picker above a card's bouts, with the chosen strategy's record
 * and the one-line key. Nothing renders while Betting Analytics is off.
 */
export default function StrategyPicker({ fights, anyLocked = false }: Props) {
  const lens = useStrategyLens()
  if (!lens || !lens.on) return null
  const { choice, setChoice, preset, status, retry, picks, ranked, options } = lens

  const rec = preset && status === 'ready' ? strategyRecord(picks, ranked, preset) : null
  const betCount = preset ? fights.filter(f => boutSide(f, preset.strategy)).length : 0

  return (
    <div
      className={`-mx-4 mb-1 border-b px-4 py-3 sm:-mx-6 sm:px-6 ${BORDER} bg-[var(--color-bg-light)] dark:bg-[var(--color-bg)]`}
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <label
          className={`flex min-w-0 flex-[1_1_250px] items-center gap-2 text-sm font-semibold ${SECONDARY_TEXT}`}
        >
          Strategy
          <select
            value={choice}
            onChange={e => setChoice(e.target.value)}
            className={`min-h-11 min-w-0 flex-1 rounded-lg border px-2.5 text-base font-medium ${BORDER} ${SURFACE} ${PRIMARY_TEXT}`}
          >
            <option value="all">All strategies</option>
            {options.map(p => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        {preset && (
          <Link
            to={`/analytics/betting-insights?preset=${preset.id}`}
            className={`inline-flex min-h-11 items-center text-sm font-semibold underline underline-offset-[3px] ${PRIMARY_TEXT}`}
          >
            Open in the builder
          </Link>
        )}
      </div>

      {status === 'loading' && (
        <p className={`mt-1.5 text-xs ${MUTED_TEXT}`}>Loading strategy records…</p>
      )}
      {status === 'error' && (
        <p className={`mt-1.5 text-xs ${DOWN}`}>
          Couldn&apos;t load strategy records.{' '}
          <button
            type="button"
            onClick={retry}
            className="min-h-11 font-semibold underline underline-offset-2"
          >
            Try again
          </button>
        </p>
      )}

      {rec && (
        <>
          <p className={`mt-1.5 text-sm leading-relaxed ${SECONDARY_TEXT}`}>
            <b className={PRIMARY_TEXT}>#{rec.rank}</b> ·{' '}
            <b className={PRIMARY_TEXT}>{rec.bets} bets</b> · Return{' '}
            <b className={`font-mono tabular-nums ${rec.roi >= 0 ? UP : DOWN}`}>
              {roiLabel(rec.roi)}
            </b>{' '}
            · Won{' '}
            <span className={`font-mono tabular-nums ${PRIMARY_TEXT}`}>
              {(rec.wonPct * 100).toFixed(1)}%
            </span>{' '}
            when the odds said{' '}
            <span className={`font-mono tabular-nums ${PRIMARY_TEXT}`}>
              {(rec.oddsPct * 100).toFixed(1)}%
            </span>{' '}
            ·{' '}
            <span
              className={`whitespace-nowrap rounded-full border px-2 py-px ${BORDER} ${PRIMARY_TEXT}`}
            >
              {rec.small
                ? 'Too few bets to judge'
                : rec.beyondLuck
                  ? 'Bigger than normal luck'
                  : 'Within normal luck'}
            </span>
          </p>
          {(rec.small || rec.brokeOn) && (
            <p className={`mt-1 text-xs ${SECONDARY_TEXT}`}>
              {rec.small && 'Fewer than 50 bets: a record this short is mostly luck. '}
              {rec.brokeOn &&
                `Ran out of money on ${shortDate(rec.brokeOn)}, after ${rec.bets} bets.`}
            </p>
          )}
        </>
      )}

      <p className={`mt-1.5 text-xs leading-normal ${MUTED_TEXT}`}>
        {preset
          ? `Bold: model's pick · BET: this strategy's bet. Bets ${betCount} of these ${fights.length} bouts at $50 each; ${
              anyLocked
                ? "a section's picks lock when it starts."
                : 'picks can change until each section starts.'
            }`
          : 'Each chip is the best-ranked strategy (50+ bets) betting that fighter, with how many others do. Tap it for the list.'}
      </p>
    </div>
  )
}
