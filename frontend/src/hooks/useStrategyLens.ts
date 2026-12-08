import { useContext } from 'react'
import { StrategyLensContext, type StrategyLensValue } from '@store/strategyLensContextValue'

/** The Upcoming page's Betting Analytics state; null outside the page (the card then shows no betting features). */
export function useStrategyLens(): StrategyLensValue | null {
  return useContext(StrategyLensContext)
}
