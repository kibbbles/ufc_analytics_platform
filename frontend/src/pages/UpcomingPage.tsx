import { useApi } from '@hooks/useApi'
import { useUrlState } from '@hooks/useUrlState'
import { upcomingService } from '@services/upcomingService'
import UpcomingEventAccordion from '@components/features/UpcomingEventAccordion'
import LoadingSkeleton from '@components/common/LoadingSkeleton'
import OddsCalculator from '@components/features/OddsCalculator'
import BettingAnalyticsSwitch from '@components/features/bettingAnalytics/BettingAnalyticsSwitch'
import { StrategyLensProvider } from '@store/StrategyLensProvider'
import { useStrategyLens } from '@hooks/useStrategyLens'

export default function UpcomingPage() {
  return (
    <StrategyLensProvider>
      <Upcoming />
    </StrategyLensProvider>
  )
}

/** The calculator is one of the betting features, so it shows only with Betting Analytics on. */
function Calculator() {
  const lens = useStrategyLens()
  return lens?.on ? <OddsCalculator picker /> : null
}

function Upcoming() {
  const { data, loading, error } = useApi(() => upcomingService.getEvents(), [])

  // All collapsed by default; the open card is ?event=, so Back and a shared link reopen it.
  const [params, patch] = useUrlState()
  const openId = params.get('event') ?? ''

  const events = data?.data ?? []

  // A bout's strategy list belongs to the card it is on, so switching cards closes it.
  function handleToggle(id: string) {
    patch({ event: openId === id ? null : id, list: null, all: null })
  }

  return (
    <div className="mx-auto max-w-[1100px]">
      <div className="mb-6">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <h1 className="type-page-title whitespace-nowrap">Upcoming Events</h1>
          <BettingAnalyticsSwitch />
        </div>
        <p className="mt-1 text-sm text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
          ML win probabilities and method predictions for every announced bout. Refreshed after the
          Sunday retrain and again on Friday and Saturday, then frozen once a fight starts.
        </p>
        <p className="mt-2 text-xs text-[var(--color-text-muted)]">
          Each bar splits a fight between its two fighters. The blue tick marks the Vegas implied
          chance for the left fighter, so the gap between the split and the tick is how far the
          model disagrees with the market.
        </p>
      </div>

      {loading && (
        <div className="space-y-3">
          {Array.from({ length: 5 }, (_, i) => (
            <div
              key={i}
              className="rounded-lg border border-[var(--color-border)] bg-white dark:bg-[var(--color-surface)] p-4"
            >
              <LoadingSkeleton lines={2} />
            </div>
          ))}
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-[var(--color-error)]/30 bg-[var(--color-error)]/10 p-6 text-center text-sm text-[var(--color-error-light)] dark:text-[var(--color-error)]">
          {error}
        </div>
      )}

      {!loading && !error && events.length === 0 && (
        <p className="py-16 text-center text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
          No upcoming events found.
        </p>
      )}

      {!loading && !error && events.length > 0 && (
        <div className="space-y-3">
          {events.map((event, index) => (
            <UpcomingEventAccordion
              key={event.id}
              event={event}
              isOpen={openId === event.id}
              isNext={index === 0}
              onToggle={() => handleToggle(event.id)}
            />
          ))}
        </div>
      )}

      <Calculator />
    </div>
  )
}
