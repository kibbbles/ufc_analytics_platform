import { createContext } from 'react'

/** The bout the EV calculator is pricing, with the current line to start from. */
export interface CalcBout {
  fightId: string
  nameA: string
  nameB: string
  /** Stored surnames, when the fighters are in the DB. */
  lastA?: string | null
  lastB?: string | null
  modelProbA: number | null
  modelProbB: number | null
  oddsA: number | null
  oddsB: number | null
}

/** Odds a visitor typed for one bout, as entered (e.g. "-150"). */
export interface CalcEntry {
  a: string
  b: string
}

export interface CalculatorContextValue {
  bout: CalcBout | null
  open: boolean
  stake: string
  /** The bout last priced, kept across reloads; null before any. */
  lastFightId: string | null
  /** What the visitor typed for this bout, if anything; otherwise the line is shown. */
  entryFor: (fightId: string) => CalcEntry | undefined
  /** Point the calculator at a bout, and open it when asked. */
  show: (bout: CalcBout, open?: boolean) => void
  setOpen: (open: boolean) => void
  setStake: (stake: string) => void
  setOdds: (bout: CalcBout, side: 'a' | 'b', value: string) => void
}

export const CalculatorContext = createContext<CalculatorContextValue | null>(null)
