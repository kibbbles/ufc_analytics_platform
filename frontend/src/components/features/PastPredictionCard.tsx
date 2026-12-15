import { Link } from 'react-router-dom'
import { Badge } from '@components/common'
import { formatDate, formatPct, EMPTY } from '@utils/format'
import { oddsLabel } from '@utils/betting'
import { sideSurname } from '@utils/fightSides'
import { actualResult, winnerName } from '@utils/pastPredictions'
import type { PastPredictionItem } from '@t/api'
import ResultCard, { RESULT_EMPHASIS } from './ResultCard'

// ── Shared helpers ────────────────────────────────────────────────────────────

/**
 * The Vegas favorite: 'a', 'b', or null for a pick'em (the same odds on both)
 * or no line. The shorter price is the favorite.
 */
function vegasFavorite(item: PastPredictionItem): 'a' | 'b' | null {
  if (item.odds_a == null || item.odds_b == null || item.odds_a === item.odds_b) return null
  return item.odds_a < item.odds_b ? 'a' : 'b'
}

/** Both moneylines, for the label-and-value rows of a search card. */
function VegasOdds({ item }: { item: PastPredictionItem }) {
  return (
    <span>
      {sideSurname(item, 'a')}{' '}
      <span className="font-mono tabular-nums">{oddsLabel(item.odds_a ?? 0)}</span>
      <span className="mx-1 text-[var(--color-text-muted)]">/</span>
      {sideSurname(item, 'b')}{' '}
      <span className="font-mono tabular-nums">{oddsLabel(item.odds_b ?? 0)}</span>
    </span>
  )
}

const PICK_RIGHT =
  'bg-[var(--color-success)]/15 text-[var(--color-success-light)] dark:text-[var(--color-success)]'
const PICK_WRONG =
  'bg-[var(--color-error)]/15 text-[var(--color-error-light)] dark:text-[var(--color-error)]'

/** Both fighters' moneylines and whether the Vegas favorite won, laid out like the Model line. */
function VegasLine({ item }: { item: PastPredictionItem }) {
  if (item.odds_a == null || item.odds_b == null) return null
  const fav = vegasFavorite(item)
  const favWon =
    fav != null && item.actual_winner_id === (fav === 'a' ? item.fighter_a_id : item.fighter_b_id)
  const settled =
    item.actual_winner_id === item.fighter_a_id ||
    item.actual_winner_id === item.fighter_b_id ||
    (item.actual_winner_id == null && item.is_correct != null)
  return (
    <div className="flex items-center gap-2 flex-wrap">
      <span className="type-label text-[var(--color-text-muted)]">Vegas</span>
      <span className="text-xs font-mono tabular-nums text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
        {sideSurname(item, 'a')} {oddsLabel(item.odds_a)}
        <span className="mx-1 text-[var(--color-text-muted)]">/</span>
        {sideSurname(item, 'b')} {oddsLabel(item.odds_b)}
      </span>
      {fav == null ? (
        <span className="text-xs text-[var(--color-text-muted)]">pick'em</span>
      ) : settled ? (
        <span
          className={`text-xs px-1.5 py-0.5 rounded font-medium ${favWon ? PICK_RIGHT : PICK_WRONG}`}
        >
          {favWon ? '✓' : '✗'} {sideSurname(item, fav)}
        </span>
      ) : null}
    </div>
  )
}

function methodColor(m: string | null | undefined): string {
  if (!m) return 'text-[var(--color-text-muted)]'
  const u = m.toUpperCase()
  if (u.includes('KO') || u.includes('TKO')) return 'text-[var(--color-primary)]'
  if (u.includes('SUB')) return 'text-[var(--color-warning-light)] dark:text-[var(--color-warning)]'
  return 'text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]'
}

interface Props {
  item: PastPredictionItem
  /**
   * `search` — a standalone bordered card, used in the fight-search results list.
   * `event`  — a borderless row inside a shared event container.
   */
  variant: 'search' | 'event'
}

export default function PastPredictionCard({ item, variant }: Props) {
  return variant === 'search' ? <SearchLayout item={item} /> : <EventLayout item={item} />
}

// ── search variant (HomePage fight search) ────────────────────────────────────

function SearchLayout({ item }: { item: PastPredictionItem }) {
  const isUpset = item.is_upset
  const isCorrect = item.is_correct

  let indicator: string
  let color: string
  if (isUpset) {
    indicator = '~'
    color = 'text-[var(--color-warning-light)] dark:text-[var(--color-warning)]'
  } else if (isCorrect) {
    indicator = '✓'
    color = 'text-[var(--color-success-light)] dark:text-[var(--color-success)]'
  } else {
    indicator = '✗'
    color = 'text-[var(--color-error-light)] dark:text-[var(--color-error)]'
  }

  return (
    <ResultCard
      to={`/past-predictions/fights/${item.fight_id}`}
      mark={indicator}
      markClass={color}
      title={`${item.fighter_a_name ?? EMPTY} vs ${item.fighter_b_name ?? EMPTY}`}
      meta={[
        item.event_name ?? '—',
        item.event_date && formatDate(item.event_date),
        item.weight_class,
      ]
        .filter(Boolean)
        .join(' · ')}
      rows={[
        {
          label: 'Predicted',
          value: (
            <>
              <span className={isCorrect ? RESULT_EMPHASIS : ''}>
                {winnerName(item, item.predicted_winner_id)}
              </span>
              {item.predicted_method && <span> via {item.predicted_method}</span>}
            </>
          ),
        },
        {
          label: 'Actual',
          value: (
            <>
              <span className={RESULT_EMPHASIS}>{actualResult(item)}</span>
              {item.actual_method && <span> via {item.actual_method}</span>}
            </>
          ),
        },
        {
          label: 'Conviction',
          value: (
            <span className="font-mono font-semibold tabular-nums">
              {formatPct(item.confidence)}
            </span>
          ),
        },
        ...(item.odds_a != null && item.odds_b != null
          ? [{ label: 'Vegas', value: <VegasOdds item={item} /> }]
          : []),
      ]}
    />
  )
}

// ── event variant (Past Prediction event page) ────────────────────────────────

function EventLayout({ item }: { item: PastPredictionItem }) {
  const isUpset = item.is_upset
  const isCorrect = item.is_correct
  const hasPred = item.predicted_winner_id != null
  // The live prediction was written after the fight started: list the fight and
  // its result, but no pick, and no link to a prediction page that has none.
  const notScored = item.not_scored_reason === 'written_after_start'
  const winnerIsA = item.actual_winner_id === item.fighter_a_id
  const predWinnerIsA = item.predicted_winner_id === item.fighter_a_id

  const resultBadge = notScored
    ? { label: 'Not scored', cls: 'bg-[var(--color-border)]/40 text-[var(--color-text-muted)]' }
    : !hasPred
      ? { label: '·', cls: 'bg-[var(--color-border)]/40 text-[var(--color-text-muted)]' }
      : isUpset
        ? {
            label: '~ Upset',
            cls: 'bg-[var(--color-warning)]/15 text-[var(--color-warning-light)] dark:text-[var(--color-warning)]',
          }
        : isCorrect
          ? {
              label: '✓',
              cls: 'bg-[var(--color-success)]/15 text-[var(--color-success-light)] dark:text-[var(--color-success)]',
            }
          : {
              label: '✗',
              cls: 'bg-[var(--color-error)]/15 text-[var(--color-error-light)] dark:text-[var(--color-error)]',
            }

  const rowClass =
    'block py-3 border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] last:border-0 space-y-1.5'

  const body = (
    <>
      {/* Fighter names + result badge */}
      <div className="flex items-start justify-between gap-3">
        <p className="font-semibold leading-snug text-sm">
          <span
            className={
              winnerIsA
                ? 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
                : 'text-[var(--color-text-muted)]'
            }
          >
            {item.fighter_a_name ?? EMPTY}
          </span>
          <span className="mx-1.5 font-normal text-[var(--color-text-muted)]">vs</span>
          <span
            className={
              !winnerIsA && item.actual_winner_id
                ? 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
                : !item.actual_winner_id
                  ? ''
                  : 'text-[var(--color-text-muted)]'
            }
          >
            {item.fighter_b_name ?? EMPTY}
          </span>
        </p>
        <span className={`shrink-0 text-xs font-semibold px-1.5 py-0.5 rounded ${resultBadge.cls}`}>
          {resultBadge.label}
        </span>
      </div>

      {/* Actual result */}
      <p className="text-xs">
        <span className="text-[var(--color-text-muted)]">Actual: </span>
        <span className="font-medium text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
          {item.actual_winner_id || item.is_correct != null ? actualResult(item) : EMPTY}
        </span>
        {item.actual_method && (
          <span className={`ml-1.5 font-medium ${methodColor(item.actual_method)}`}>
            · {item.actual_method}
          </span>
        )}
      </p>

      {/* Event + date + weight class + title badge */}
      <div className="flex items-center gap-1.5 flex-wrap">
        {item.is_title_fight && !item.is_interim_title && <Badge variant="warning">Title</Badge>}
        {item.is_interim_title && <Badge variant="warning">Interim</Badge>}
        {item.is_bmf && <Badge variant="warning">BMF</Badge>}
        <p className="text-xs text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
          {item.event_name ?? '—'}
          {item.event_date ? ` · ${formatDate(item.event_date)}` : ''}
          {item.weight_class ? ` · ${item.weight_class}` : ''}
        </p>
      </div>

      {/* Model row */}
      <div className="flex items-center gap-2 pt-0.5 flex-wrap">
        <span className="type-label text-[var(--color-text-muted)]">Model</span>
        {notScored ? (
          <span className="text-xs text-[var(--color-text-muted)]">
            Not scored: written after the fight started.
          </span>
        ) : hasPred && item.win_prob_a != null && item.win_prob_b != null ? (
          <>
            <span className="text-xs font-mono tabular-nums text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
              {sideSurname(item, 'a')} {formatPct(item.win_prob_a)}
              <span className="mx-1 text-[var(--color-text-muted)]">/</span>
              {sideSurname(item, 'b')} {formatPct(item.win_prob_b)}
            </span>
            <span
              className={`text-xs px-1.5 py-0.5 rounded font-medium ${
                isCorrect
                  ? 'bg-[var(--color-success)]/15 text-[var(--color-success-light)] dark:text-[var(--color-success)]'
                  : 'bg-[var(--color-error)]/15 text-[var(--color-error-light)] dark:text-[var(--color-error)]'
              }`}
            >
              {isCorrect ? '✓' : '✗'}{' '}
              {predWinnerIsA ? sideSurname(item, 'a') : sideSurname(item, 'b')}
            </span>
            <span className="text-xs text-[var(--color-text-muted)] font-mono tabular-nums">
              · {formatPct(item.confidence)} conviction
            </span>
          </>
        ) : (
          <span className="text-xs text-[var(--color-text-muted)]">{EMPTY} no prediction</span>
        )}
      </div>

      <VegasLine item={item} />
    </>
  )

  if (notScored) return <div className={rowClass}>{body}</div>

  return (
    <Link
      to={`/past-predictions/fights/${item.fight_id}`}
      className={`${rowClass} hover:bg-[var(--color-border)]/10 transition-colors`}
    >
      {body}
    </Link>
  )
}
