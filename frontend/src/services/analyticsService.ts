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

  getBettingPicks: () =>
    apiClient
      .get<BettingPicksResponse>('/analytics/betting-insights/picks')
      .then((r) => r.data),
}
