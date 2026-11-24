import { apiClient } from './api'
import type { LiveEvent } from '@t/api'

export const liveService = {
  getEvent: (eventId: string) =>
    apiClient.get<LiveEvent>(`/live/events/${eventId}`).then(r => r.data),
}
