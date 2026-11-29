import { apiClient } from './api'
import type {
  UpcomingEventListResponse,
  UpcomingEventWithFights,
  UpcomingFight,
  UpcomingFightBreakdown,
} from '@t/api'

export const upcomingService = {
  getEvents: () =>
    apiClient.get<UpcomingEventListResponse>('/upcoming/events').then((r) => r.data),

  getEventWithFights: (id: string) =>
    apiClient.get<UpcomingEventWithFights>(`/upcoming/events/${id}`).then((r) => r.data),

  getFightById: (id: string) =>
    apiClient.get<UpcomingFight>(`/upcoming/fights/${id}`).then((r) => r.data),

  getFightBreakdown: (id: string) =>
    apiClient.get<UpcomingFightBreakdown>(`/upcoming/fights/${id}/breakdown`).then((r) => r.data),
}
