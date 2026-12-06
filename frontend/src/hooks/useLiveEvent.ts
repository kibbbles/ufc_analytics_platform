import { useEffect, useState } from 'react'
import { liveService } from '@services/liveService'
import type { LiveEvent } from '@t/api'

// 30 s matches the API's 15 s cache: a viewer never waits more than about
// 45 s for a result the poller already has. VITE_LIVE_POLL_MS shortens it for
// local replays, which run an event at about 40x (docs/live-replay.md).
const POLL_MS = Number(import.meta.env.VITE_LIVE_POLL_MS) || 30_000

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

    const load = () => {
      liveService
        .getEvent(eventId)
        .then(d => {
          if (cancelled) return
          if (d === null) unavailable = true
          setData(d)
          setError(null)
        })
        .catch((err: Error) => {
          if (!cancelled) setError(err.message)
        })
        .finally(() => {
          if (cancelled || unavailable) return
          clearTimeout(timer)
          if (document.visibilityState === 'visible') timer = setTimeout(load, POLL_MS)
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
