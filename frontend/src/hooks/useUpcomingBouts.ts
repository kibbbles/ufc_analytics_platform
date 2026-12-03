import { useEffect, useState } from 'react'
import { upcomingService } from '@services/upcomingService'
import type { CalcBout } from '@store/calculatorContextValue'
import { boutFromFight } from '@utils/calculatorBout'

export interface BoutGroup {
  eventId: string
  eventName: string
  bouts: CalcBout[]
}

// One fetch of every upcoming card per page load, shared by every calculator that asks.
let cache: Promise<BoutGroup[]> | null = null

async function loadAll(): Promise<BoutGroup[]> {
  const { data: events } = await upcomingService.getEvents()
  const cards = await Promise.all(events.map(e => upcomingService.getEventWithFights(e.id)))
  return cards
    .map(c => ({
      eventId: c.id,
      eventName: c.event_name ?? 'Upcoming event',
      // The calculator prices against the model, so only bouts with a prediction.
      bouts: c.fights.filter(f => f.prediction != null).map(boutFromFight),
    }))
    .filter(g => g.bouts.length > 0)
}

/** Every upcoming bout with a prediction, grouped by event in card order; fetched once `enabled`. */
export function useUpcomingBouts(enabled: boolean) {
  const [groups, setGroups] = useState<BoutGroup[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!enabled || groups) return
    let live = true
    cache ??= loadAll()
    cache.then(
      g => live && setGroups(g),
      () => {
        cache = null // let the next open try again
        if (live) setError('Could not load the upcoming bouts.')
      },
    )
    return () => {
      live = false
    }
  }, [enabled, groups])

  return { groups, error }
}
