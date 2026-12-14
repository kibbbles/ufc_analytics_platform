import type { PastPredictionItem } from '@t/api'

export function winnerName(item: PastPredictionItem, id: string | null | undefined): string {
  if (!id) return '—'
  if (id === item.fighter_a_id) return item.fighter_a_name ?? '—'
  if (id === item.fighter_b_id) return item.fighter_b_name ?? '—'
  return '—'
}

/**
 * Who won, or "Draw" / "No contest" for a settled fight with no winner. A draw
 * is always a decision; a no contest never is ("Overturned", "Could Not
 * Continue"). Both score as a wrong pick, for the model and for Vegas.
 */
export function actualResult(item: PastPredictionItem): string {
  if (item.actual_winner_id) return winnerName(item, item.actual_winner_id)
  if (item.is_correct == null) return '—'
  return noWinnerLabel(item.actual_method)
}

/** A settled fight with no winner: a draw is always a decision, a no contest never is. */
export function noWinnerLabel(method: string | null | undefined): 'Draw' | 'No contest' {
  return method?.startsWith('Decision') ? 'Draw' : 'No contest'
}
