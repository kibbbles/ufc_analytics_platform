import { apiClient } from './api'
import type { LiveEvent } from '@t/api'

export const liveService = {
  /** The card's live state, or null when the API has none to give (404): live
   *  results are switched off (shadow mode) or the event is unknown. */
  getEvent: (eventId: string) =>
    apiClient
      .get<LiveEvent>(`/live/events/${eventId}`, {
        validateStatus: status => status === 200 || status === 404,
      })
      .then(r => (r.status === 404 ? null : r.data)),
}
