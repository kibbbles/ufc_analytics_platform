import { describe, expect, it } from 'vitest'
import type { PastPredictionItem } from '@t/api'
import { actualResult, noWinnerLabel } from './pastPredictions'

const base = {
  fighter_a_id: 'A',
  fighter_a_name: 'Chris Padilla',
  fighter_b_id: 'B',
  fighter_b_name: 'MarQuel Mederos',
} as PastPredictionItem

describe('actualResult', () => {
  it('names the winner', () => {
    expect(actualResult({ ...base, actual_winner_id: 'B', is_correct: false })).toBe(
      'MarQuel Mederos',
    )
  })
  it('calls a settled decision with no winner a draw', () => {
    expect(
      actualResult({
        ...base,
        actual_winner_id: null,
        is_correct: false,
        actual_method: 'Decision - Majority',
      }),
    ).toBe('Draw')
  })
  it('calls any other settled fight with no winner a no contest', () => {
    expect(
      actualResult({
        ...base,
        actual_winner_id: null,
        is_correct: false,
        actual_method: 'Could Not Continue',
      }),
    ).toBe('No contest')
  })
  it('shows a dash while the result is not in', () => {
    expect(actualResult({ ...base, actual_winner_id: null, is_correct: null })).toBe('—')
  })
})

describe('noWinnerLabel', () => {
  it('reads a decision as a draw and anything else as a no contest', () => {
    expect(noWinnerLabel('Decision - Split')).toBe('Draw')
    expect(noWinnerLabel('Overturned')).toBe('No contest')
  })
})
