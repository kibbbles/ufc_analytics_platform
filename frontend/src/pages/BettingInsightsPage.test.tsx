// @vitest-environment jsdom
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'
import type { BettingPick } from '@t/api'
import BettingInsightsPage from './BettingInsightsPage'

const pick = (i: number): BettingPick => ({
  fight_id: `F${i}`,
  event_name: 'UFC 1',
  event_date: `2026-05-${String((i % 28) + 1).padStart(2, '0')}`,
  weight_class: 'Lightweight',
  is_title_fight: false,
  is_interim_title: false,
  is_main_event: false,
  fighter_a_id: 'A',
  fighter_a_name: 'Alpha One',
  fighter_b_id: 'B',
  fighter_b_name: 'Bravo Two',
  a_won: i % 2 === 0,
  actual_method: 'KO/TKO',
  model_picked_a: true,
  win_prob_a: 0.6,
  conviction: 0.2,
  odds_a: -200,
  odds_b: 170,
  implied_prob_a: 0.667,
  implied_prob_b: 0.37,
  age_diff_years: -4,
  reach_diff_inches: 2,
  height_diff_inches: 1,
  win_streak_diff: 1,
  ufc_debut_a: false,
  ufc_debut_b: false,
  layoff_days_a: 120,
  layoff_days_b: 200,
  ko_loss_last_a: false,
  ko_loss_last_b: false,
  weight_move_a: 0,
  weight_move_b: 0,
  style: null,
})

vi.mock('@services/analyticsService', () => ({
  analyticsService: {
    getBettingPicks: () =>
      Promise.resolve({ picks: Array.from({ length: 10 }, (_, i) => pick(i)) }),
  },
}))

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver
  window.scrollTo = () => {}
})
afterEach(cleanup)

function Where() {
  return <output data-testid="search">{useLocation().search}</output>
}

function setup(url: string) {
  render(
    <MemoryRouter initialEntries={[url]}>
      <BettingInsightsPage />
      <Where />
    </MemoryRouter>,
  )
}

describe('BettingInsightsPage strategy in the URL', () => {
  it('opens the builder on a ?preset= link and keeps the link while the strategy is that preset', async () => {
    setup('/analytics/betting-insights?preset=dog-hunter')
    expect(await screen.findByText(/\+150 or longer · /)).toBeTruthy()
    await waitFor(() => expect(screen.getByTestId('search').textContent).toBe('?preset=dog-hunter'))
  })

  it('drops an unknown preset and opens on the default strategy', async () => {
    setup('/analytics/betting-insights?preset=nope&tab=board')
    await screen.findByRole('table')
    await waitFor(() => expect(screen.getByTestId('search').textContent).toBe('?tab=board'))
  })

  it('opens a strategy written field by field, with its stake and date range', async () => {
    setup('/analytics/betting-insights?back=model,young&conv=10_60&stake=100&range=3M')
    expect(await screen.findByText(/conviction \+?10pp or more/)).toBeTruthy()
    expect(screen.getByText(/\$100 a bet/)).toBeTruthy()
    expect(screen.getByRole('button', { name: '3M' }).getAttribute('aria-pressed')).toBe('true')
    await waitFor(() =>
      expect(screen.getByTestId('search').textContent).toBe(
        '?back=model,young&conv=10_60&stake=100&range=3M',
      ),
    )
  })
})
