import { apiClient } from './api'
import type {
  UpcomingBoutListResponse,
  UpcomingEventListResponse,
  UpcomingEventWithFights,
  UpcomingFight,
  FightBreakdown,
} from '@t/api'

export const upcomingService = {
  getEvents: () => apiClient.get<UpcomingEventListResponse>('/upcoming/events').then(r => r.data),

  getEventWithFights: (id: string) =>
    apiClient.get<UpcomingEventWithFights>(`/upcoming/events/${id}`).then(r => r.data),

  getBouts: () => apiClient.get<UpcomingBoutListResponse>('/upcoming/bouts').then(r => r.data),

  getFightById: (id: string) =>
    apiClient.get<UpcomingFight>(`/upcoming/fights/${id}`).then(r => r.data),

  getFightBreakdown: (id: string) =>
    apiClient.get<FightBreakdown>(`/upcoming/fights/${id}/breakdown`).then(r => r.data),
}
