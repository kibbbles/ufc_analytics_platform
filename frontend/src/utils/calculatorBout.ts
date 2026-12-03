import type { UpcomingFight } from '@t/api'
import type { CalcBout } from '@store/calculatorContextValue'
import { EMPTY } from '@utils/format'

/** The calculator's view of an upcoming bout: names, model probabilities and the current line. */
export function boutFromFight(f: UpcomingFight): CalcBout {
  return {
    fightId: f.id,
    nameA: f.fighter_a_name ?? EMPTY,
    nameB: f.fighter_b_name ?? EMPTY,
    modelProbA: f.prediction?.win_prob_a ?? null,
    modelProbB: f.prediction?.win_prob_b ?? null,
    oddsA: f.odds_a,
    oddsB: f.odds_b,
  }
}
