import { createContext } from 'react'
import type { BettingPick } from '@t/api'
import type { Preset, Ranked } from '@utils/betting'

/** 'all' for All strategies, else a preset id. */
export type StrategyChoice = 'all' | string

export interface StrategyLensValue {
  /** The Betting Analytics switch. */
  on: boolean
  setOn: (on: boolean) => void
  choice: StrategyChoice
  setChoice: (c: StrategyChoice) => void
  /** The chosen preset in single-strategy mode, else null. */
  preset: Preset | null
  /** Loading the settled picks the strategies are ranked on. */
  status: 'off' | 'loading' | 'error' | 'ready'
  retry: () => void
  picks: BettingPick[]
  ranked: Ranked[]
  /** The presets the card can show, best rank first. */
  options: Preset[]
}

export const StrategyLensContext = createContext<StrategyLensValue | null>(null)
