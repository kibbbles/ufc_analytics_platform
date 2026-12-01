import { apiClient } from './api'
import type {
  BettingPicksResponse,
  FighterEnduranceResponse,
  StyleEvolutionResponse,
} from '@t/api'

export const analyticsService = {
  getStyleEvolution: (weightClass?: string) =>
    apiClient
      .get<StyleEvolutionResponse>('/analytics/style-evolution', {
        params: weightClass ? { weight_class: weightClass } : {},
      })
      .then((r) => r.data),

  getFighterEndurance: (fighterId: string) =>
    apiClient
      .get<FighterEnduranceResponse>(`/analytics/fighter-endurance/${fighterId}`)
      .then((r) => r.data),

  // A server that has not warmed its caches yet (a worker restart) builds
  // the picks on this request, which takes up to ~35 s; the default 15 s
  // timeout would show an error for a page that is about to load.
  getBettingPicks: () =>
    apiClient
      .get<BettingPicksResponse>('/analytics/betting-insights/picks', { timeout: 60_000 })
      .then((r) => r.data),
}
