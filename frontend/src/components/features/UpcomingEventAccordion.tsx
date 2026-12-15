import { useState, useEffect, useRef } from 'react'
import { upcomingService } from '@services/upcomingService'
import type { UpcomingEventListItem, UpcomingEventWithFights } from '@t/api'
import UpcomingFightCard from './UpcomingFightCard'
import LiveCard from './LiveCard'
import LoadingSpinner from '@components/common/LoadingSpinner'
import { useLiveEvent } from '@hooks/useLiveEvent'
import StrategyPicker from './bettingAnalytics/StrategyPicker'
import { sectionStarted } from '@utils/liveCard'

interface Props {
  event: UpcomingEventListItem
  isOpen: boolean
  isNext: boolean
  onToggle: () => void
}

function formatDate(iso: string | null): string {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    timeZone: 'UTC',
  })
}

/** Cards dated yesterday, today or tomorrow (UTC) can be live; nothing else polls. */
function mayBeLive(iso: string | null): boolean {
  if (!iso) return false
  const eventDay = Date.parse(`${iso.slice(0, 10)}T00:00:00Z`)
  const today = Date.parse(`${new Date().toISOString().slice(0, 10)}T00:00:00Z`)
  return Math.abs(eventDay - today) <= 86_400_000
}

function isHighlighted(name: string | null): boolean {
  if (!name) return false
  return /^UFC \d+/.test(name) || name.toLowerCase().includes('freedom')
}

export default function UpcomingEventAccordion({ event, isOpen, isNext, onToggle }: Props) {
  const [fightCard, setFightCard] = useState<UpcomingEventWithFights | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const requestedRef = useRef(false)

  // Lazy-fetch: only load fight card on first open. The ref guard dedupes
  // rather than a state flag, so nothing is set synchronously in the effect
  // body. The cancelled flag drops a resolved response if the accordion
  // unmounts mid-flight instead of setting state on a dead component; a
  // request cancelled before it settled releases the guard, so a remount (or
  // React's development double run of a card that starts open) asks again.
  useEffect(() => {
    if (!isOpen || requestedRef.current) return
    requestedRef.current = true
    let cancelled = false
    let settled = false
    upcomingService
      .getEventWithFights(event.id)
      .then(data => {
        settled = true
        if (!cancelled) setFightCard(data)
      })
      .catch((err: Error) => {
        settled = true
        if (!cancelled) setError(err.message)
      })
    return () => {
      cancelled = true
      if (!settled) requestedRef.current = false
    }
  }, [isOpen, event.id, attempt])

  // Clearing the guard alone would not refire the effect, since isOpen and
  // event.id are unchanged - bumping attempt is what re-triggers the fetch.
  function retry() {
    requestedRef.current = false
    setError(null)
    setAttempt(a => a + 1)
  }

  // Derived, not stored: in flight is exactly "opened, with neither result yet".
  const loading = isOpen && fightCard === null && error === null

  const highlighted = isHighlighted(event.event_name)

  // Live state for fight-day cards, only while the card is open. If it fails,
  // the card below still renders from the upcoming endpoint as before.
  const { data: live } = useLiveEvent(event.id, isOpen && mayBeLive(event.event_date))

  return (
    <div className="overflow-hidden rounded-lg border border-[var(--color-border-light)] bg-white dark:border-[var(--color-border)] dark:bg-[var(--color-surface)]">
      {/* Header — always visible */}
      <button
        onClick={onToggle}
        data-keeps-calculator
        className="flex w-full items-center justify-between gap-3 px-4 py-4 text-left transition-colors active:bg-[var(--color-border)]/20 sm:px-6"
        aria-expanded={isOpen}
      >
        {/* Same width as the chevron, so the centred text sits on the card's true centre. */}
        <span className="h-5 w-5 shrink-0" aria-hidden="true" />
        <div className="flex min-w-0 flex-1 flex-col items-center gap-1.5 text-center sm:gap-1">
          {/* Red is kept for the NEXT badge only; a numbered event gets an outline. */}
          <div className="flex flex-col items-center gap-1.5 sm:flex-row sm:gap-2.5">
            {(isNext || highlighted) && (
              <span className="flex gap-2">
                {isNext && (
                  <span className="type-badge rounded bg-[var(--color-primary)] px-1.5 py-0.5 text-white">
                    Next
                  </span>
                )}
                {highlighted && (
                  <span className="type-badge rounded border border-[var(--color-text-muted)] px-1.5 py-px text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
                    Numbered
                  </span>
                )}
              </span>
            )}
            <span className="font-semibold leading-snug text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)] sm:text-lg">
              {event.event_name ?? 'Unnamed Event'}
            </span>
          </div>
          <div className="flex min-w-0 flex-wrap justify-center gap-x-1.5 text-xs text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
            <span className="whitespace-nowrap">{formatDate(event.event_date)}</span>
            {/* Phones: "date · bouts" on one line and the location on its own line
                below, so no line starts with a separator. sm+: one line. */}
            {event.location && (
              <span className="order-last basis-full sm:order-none sm:basis-auto">
                <span aria-hidden="true" className="hidden sm:inline">
                  ·{' '}
                </span>
                {event.location}
              </span>
            )}
            <span className="whitespace-nowrap">
              <span aria-hidden="true">· </span>
              {event.fight_count} {event.fight_count === 1 ? 'bout' : 'bouts'}
            </span>
          </div>
        </div>

        {/* Chevron */}
        <svg
          className={`h-5 w-5 shrink-0 text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)] transition-transform duration-200 ${
            isOpen ? 'rotate-180' : ''
          }`}
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
          aria-hidden="true"
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
        </svg>
      </button>

      {/* Expandable fight card */}
      {isOpen && (
        <div className="px-4 pb-2 sm:px-6 sm:pb-4">
          {loading && (
            <div className="flex justify-center py-6">
              <LoadingSpinner />
            </div>
          )}
          {error && (
            <div className="py-4 text-center">
              <p className="text-sm text-[var(--color-error-light)] dark:text-[var(--color-error)]">
                {error}
              </p>
              <button
                onClick={retry}
                className="mt-2 rounded border border-[var(--color-border)] px-3 py-2 text-xs font-semibold text-[var(--color-text-secondary-light)] transition-colors hover:border-[var(--color-primary)] hover:text-[var(--color-primary)] dark:text-[var(--color-text-secondary)]"
              >
                Try again
              </button>
            </div>
          )}
          {fightCard && !loading && live && (
            <LiveCard
              live={live}
              fights={fightCard.fights}
              header={
                <StrategyPicker
                  fights={fightCard.fights}
                  anyLocked={live.sections.some(sec => sectionStarted(live, sec.key))}
                />
              }
            />
          )}
          {fightCard && !loading && !live && fightCard.fights.length > 0 && (
            <StrategyPicker fights={fightCard.fights} />
          )}
          {fightCard &&
            !loading &&
            !live &&
            (fightCard.fights.length > 0 ? (
              fightCard.fights.map(fight => <UpcomingFightCard key={fight.id} fight={fight} />)
            ) : (
              <p className="py-4 text-center text-sm text-[var(--color-text-muted)]">
                No bouts announced yet.
              </p>
            ))}
        </div>
      )}
    </div>
  )
}
