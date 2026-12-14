import { useEffect, useState } from 'react'
import { liveService } from '@services/liveService'
import type { LiveEvent } from '@t/api'

// While the card is live the page asks every 10 s. With the API's 5 s cache
// and the poller's 10 s checks, a result shows within about 25 s of UFC.com
// posting it. Before and after the card, every 30 s is plenty.
// VITE_LIVE_POLL_MS overrides both for local replays, which run an event at
// about 40x (docs/live-replay.md).
const OVERRIDE_MS = Number(import.meta.env.VITE_LIVE_POLL_MS)
export const LIVE_POLL_MS = OVERRIDE_MS || 10_000
export const IDLE_POLL_MS = OVERRIDE_MS || 30_000

export function pollDelay(event: LiveEvent | null): number {
  return event?.state === 'live' ? LIVE_POLL_MS : IDLE_POLL_MS
}

/**
 * Fight-night state of one card, refreshed while the tab is visible.
 * Returns null until the first response, and keeps the last good response
 * when a refresh fails rather than blanking the card. A 404 means the API has
 * no live results for this card (switched off, or unknown event): data stays
 * null, so the page shows the card as it would without them, and polling stops.
 */
export function useLiveEvent(eventId: string, enabled: boolean) {
  const [data, setData] = useState<LiveEvent | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let unavailable = false
    let delay = IDLE_POLL_MS

    const load = () => {
      liveService
        .getEvent(eventId)
        .then(d => {
          if (cancelled) return
          if (d === null) unavailable = true
          delay = pollDelay(d)
          setData(d)
          setError(null)
        })
        .catch((err: Error) => {
          if (!cancelled) setError(err.message)
        })
        .finally(() => {
          if (cancelled || unavailable) return
          clearTimeout(timer)
          if (document.visibilityState === 'visible') timer = setTimeout(load, delay)
        })
    }
    const onVisible = () => {
      if (unavailable) return
      if (document.visibilityState === 'visible') {
        clearTimeout(timer)
        load()
      } else {
        clearTimeout(timer)
      }
    }

    load()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      cancelled = true
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [eventId, enabled])

  return { data, error }
}
