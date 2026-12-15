import { Link } from 'react-router-dom'
import type { UpcomingFight } from '@t/api'
import { Badge } from '@components/common'
import { EMPTY } from '@utils/format'
import { useStrategyLens } from '@hooks/useStrategyLens'
import { boutSide } from '@utils/strategyLens'
import BoutLens, { type BoutLive } from './bettingAnalytics/BoutLens'

interface Props {
  fight: UpcomingFight
  /** Fight-night state, from the live card: locks the bet and hides its result with the fight's. */
  live?: BoutLive
}

/**
 * Marks the fighter the chosen strategy bets on: beside the name from sm up, and
 * on the percent row on a phone, where the name needs the whole width.
 */
function BetTag({ phone }: { phone?: boolean }) {
  return (
    <span
      className={`type-badge shrink-0 self-center rounded border border-current px-1 leading-4 ${phone ? 'sm:hidden' : 'hidden sm:inline-block'}`}
    >
      BET
    </span>
  )
}

function pct(value: number | null): string {
  if (value == null) return EMPTY
  return `${(value * 100).toFixed(1)}%`
}

function fmtOdds(o: number | null): string {
  if (o == null) return EMPTY
  return o > 0 ? `+${o}` : `${o}`
}

/** Keeps the Vegas label inside the bar: anchored left near 0%, right near 100%. */
function labelShift(p: number): string {
  if (p > 0.85) return '-translate-x-full'
  if (p < 0.15) return 'translate-x-0'
  return '-translate-x-1/2'
}

const PRIMARY_TEXT = 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
const SECONDARY_TEXT =
  'text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]'
const MUTED_TEXT = 'text-[var(--color-text-muted)]'
const ACCENT_TEXT = 'text-[var(--color-accent-light)] dark:text-[var(--color-accent)]'

export default function UpcomingFightCard({ fight, live }: Props) {
  const {
    fighter_a_name,
    fighter_b_name,
    weight_class,
    is_title_fight,
    is_interim_title,
    is_bmf,
    prediction,
    implied_prob_a,
    odds_a,
    odds_b,
  } = fight

  const probA = prediction?.win_prob_a ?? null
  const probB = prediction?.win_prob_b ?? null
  const hasPrediction = probA != null && probB != null
  const aWins = hasPrediction && probA >= probB
  const conviction = hasPrediction ? (Math.max(probA, probB) - 0.5) * 2 : null
  const hasLine = implied_prob_a != null
  const hasOdds = odds_a != null && odds_b != null
  const lens = useStrategyLens()
  const betSide = lens?.on && lens.preset ? boutSide(fight, lens.preset.strategy) : null

  return (
    // The whole row is the link: the Link's ::after stretches over the row.
    <div className="relative border-t border-[var(--color-border-light)] px-1 py-4 transition-colors hover:bg-[var(--color-border)]/20 active:bg-[var(--color-border)]/30 dark:border-[var(--color-border)]">
      {/* Weight class + title badge, conviction on the right */}
      <div className="mb-2 flex items-center justify-between gap-3">
        <span className="flex min-w-0 items-center gap-2">
          {is_title_fight && !is_interim_title && <Badge variant="warning">Title</Badge>}
          {is_interim_title && <Badge variant="warning">Interim</Badge>}
          {is_bmf && <Badge variant="warning">BMF</Badge>}
          <span className={`truncate text-xs ${MUTED_TEXT}`}>{weight_class ?? EMPTY}</span>
        </span>
        {conviction != null && (
          <span className={`shrink-0 text-xs ${SECONDARY_TEXT}`}>
            Conviction{' '}
            <span className={`font-mono tabular-nums ${PRIMARY_TEXT}`}>{pct(conviction)}</span>
          </span>
        )}
      </div>

      {/* Names, win probabilities and odds. Both names stay full strength; the pick is shown by weight. */}
      <Link
        to={`/upcoming/fights/${fight.id}`}
        className={`grid grid-cols-2 gap-3 ${PRIMARY_TEXT} after:absolute after:inset-0 after:content-[''] sm:flex sm:items-baseline sm:justify-between sm:gap-4`}
      >
        <span className="flex min-w-0 flex-col gap-0.5 max-sm:justify-between sm:flex-row sm:items-baseline sm:gap-3">
          <span
            className={`flex min-w-0 items-center gap-1.5 text-md sm:text-base ${aWins ? 'font-semibold' : 'font-normal'}`}
          >
            {betSide === 'a' && <BetTag />}
            <span className="min-w-0 break-words sm:truncate">{fighter_a_name ?? EMPTY}</span>
          </span>
          <span className="flex items-baseline gap-2">
            {betSide === 'a' && <BetTag phone />}
            <span
              className={`font-mono text-md tabular-nums sm:text-base ${aWins ? 'font-semibold' : 'font-normal'}`}
            >
              {pct(probA)}
            </span>
            {hasOdds && (
              <span className={`font-mono text-xs tabular-nums ${SECONDARY_TEXT}`}>
                {fmtOdds(odds_a)}
              </span>
            )}
          </span>
        </span>
        <span className="flex min-w-0 flex-col items-end gap-0.5 text-right max-sm:justify-between sm:flex-row-reverse sm:items-baseline sm:gap-3">
          <span
            className={`flex min-w-0 items-center gap-1.5 text-md sm:text-base ${hasPrediction && !aWins ? 'font-semibold' : 'font-normal'}`}
          >
            <span className="min-w-0 break-words sm:truncate">{fighter_b_name ?? EMPTY}</span>
            {betSide === 'b' && <BetTag />}
          </span>
          <span className="flex items-baseline gap-2">
            {hasOdds && (
              <span className={`font-mono text-xs tabular-nums ${SECONDARY_TEXT}`}>
                {fmtOdds(odds_b)}
              </span>
            )}
            <span
              className={`font-mono text-md tabular-nums sm:text-base ${hasPrediction && !aWins ? 'font-semibold' : 'font-normal'}`}
            >
              {pct(probB)}
            </span>
            {betSide === 'b' && <BetTag phone />}
          </span>
        </span>
      </Link>

      {/* Probability bar with the Vegas tick */}
      {hasPrediction ? (
        <div
          className={`pointer-events-none relative mt-3 flex h-2.5 ${hasLine ? 'mb-5' : ''}`}
          role="img"
          aria-label={`Model: ${pct(probA)} ${fighter_a_name ?? ''}, ${pct(probB)} ${fighter_b_name ?? ''}${hasLine ? `. Vegas: ${pct(implied_prob_a)} ${fighter_a_name ?? ''}` : ''}`}
        >
          <span
            className="rounded-l-[3px] bg-[var(--color-prob-a-light)] dark:bg-[var(--color-prob-a)]"
            style={{ width: `${probA * 100}%` }}
          />
          <span className="ml-0.5 flex-1 rounded-r-[3px] bg-[var(--color-prob-b-light)] dark:bg-[var(--color-prob-b)]" />
          {hasLine && (
            <>
              <span
                className="absolute -top-1 -bottom-1 border-l-2 border-[var(--color-accent-light)] dark:border-[var(--color-accent)]"
                style={{ left: `${implied_prob_a * 100}%` }}
              />
              <span
                className={`absolute top-4 whitespace-nowrap text-xs ${ACCENT_TEXT} ${labelShift(implied_prob_a)}`}
                style={{ left: `${implied_prob_a * 100}%` }}
              >
                Vegas <span className="font-mono tabular-nums">{pct(implied_prob_a)}</span>
              </span>
            </>
          )}
        </div>
      ) : (
        <p className={`mt-2 text-xs ${MUTED_TEXT}`}>No prediction for this bout yet.</p>
      )}

      <BoutLens fight={fight} live={live} />
    </div>
  )
}
