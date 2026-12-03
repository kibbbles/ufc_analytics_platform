import { useEffect, useState } from 'react'
import { upcomingService } from '@services/upcomingService'
import type { CalcBout } from '@store/calculatorContextValue'
import { boutFromListing } from '@utils/calculatorBout'

export interface BoutGroup {
  eventId: string
  eventName: string
  bouts: CalcBout[]
}

// One request per page load, shared by every calculator that asks.
let cache: Promise<BoutGroup[]> | null = null

async function load(): Promise<BoutGroup[]> {
  const { data } = await upcomingService.getBouts()
  // The API returns bouts in event then card order, so grouping keeps that order.
  const groups: BoutGroup[] = []
  for (const b of data) {
    let g = groups[groups.length - 1]
    if (!g || g.eventId !== b.event_id) {
      g = { eventId: b.event_id, eventName: b.event_name ?? 'Upcoming event', bouts: [] }
      groups.push(g)
    }
    g.bouts.push(boutFromListing(b))
  }
  return groups
}

/** Every predicted upcoming bout, grouped by event in card order; fetched once `enabled`. */
export function useUpcomingBouts(enabled: boolean) {
  const [groups, setGroups] = useState<BoutGroup[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!enabled || groups) return
    let live = true
    cache ??= load()
    cache.then(
      g => live && setGroups(g),
      () => {
        cache = null // let the next try go out again
        if (live) setError('Could not load the upcoming bouts.')
      },
    )
    return () => {
      live = false
    }
  }, [enabled, groups])

  return { groups, error }
}
