// @vitest-environment jsdom
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { StrictMode } from 'react'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router-dom'
import type { BettingPick, LiveEvent, UpcomingFight } from '@t/api'
import { CalculatorProvider } from '@store/CalculatorContext'
import { StrategyLensProvider } from '@store/StrategyLensProvider'
import UpcomingPage from '@pages/UpcomingPage'
import LiveCard from '../LiveCard'

// 70 settled fights, the model on the favorite: 60 with a -200 favorite and a +170 underdog, the favorite
// winning 2 of 3, and 10 short underdogs at +140 that all lose (so Dog hunter ranks above Always the underdog).
const picks: BettingPick[] = Array.from({ length: 70 }, (_, i) => ({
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
  a_won: i % 3 !== 0,
  actual_method: 'KO/TKO',
  model_picked_a: true,
  win_prob_a: 0.6,
  conviction: 0.2,
  odds_a: -200,
  odds_b: 170,
  implied_prob_a: 0.667,
  implied_prob_b: 0.37,
  ...(i >= 60 && {
    a_won: true,
    odds_a: -160,
    odds_b: 140,
    implied_prob_a: 0.615,
    implied_prob_b: 0.417,
  }),
  age_diff_years: null,
  reach_diff_inches: null,
  height_diff_inches: null,
  win_streak_diff: null,
  ufc_debut_a: false,
  ufc_debut_b: false,
  layoff_days_a: null,
  layoff_days_b: null,
  ko_loss_last_a: false,
  ko_loss_last_b: false,
  weight_move_a: null,
  weight_move_b: null,
  style: null,
}))

function fight(
  id: string,
  a: string,
  b: string,
  odds_a: number | null,
  odds_b: number | null,
  prob: number,
): UpcomingFight {
  const imp = (o: number) => (o < 0 ? -o / (100 - o) : 100 / (o + 100))
  return {
    id,
    event_id: 'E1',
    fighter_a_name: a,
    fighter_b_name: b,
    fighter_a_id: `${id}a`,
    fighter_b_id: `${id}b`,
    weight_class: 'Heavyweight',
    is_title_fight: false,
    is_interim_title: false,
    odds_a,
    odds_b,
    implied_prob_a: odds_a == null ? null : imp(odds_a),
    implied_prob_b: odds_b == null ? null : imp(odds_b),
    prediction: {
      win_prob_a: prob,
      win_prob_b: 1 - prob,
      method_ko_tko: null,
      method_sub: null,
      method_dec: null,
      model_version: 'v1',
      features_json: null,
    },
  }
}
const FIGHTS = [
  fight('U1', 'Alex Pereira', 'Sergei Pavlovich', 165, -195, 0.3),
  fight('U2', 'Damian Pinas', 'Chris Ewert', null, null, 0.57),
]

vi.mock('@services/analyticsService', () => ({
  analyticsService: { getBettingPicks: () => Promise.resolve({ picks }) },
}))
vi.mock('@services/upcomingService', () => ({
  upcomingService: {
    getEvents: () =>
      Promise.resolve({
        data: [
          {
            id: 'E1',
            event_name: 'UFC 335: Test',
            event_date: '2030-01-01',
            location: null,
            is_numbered: true,
            fight_count: 2,
          },
        ],
      }),
    getEventWithFights: () =>
      Promise.resolve({
        id: 'E1',
        event_name: 'UFC 335: Test',
        event_date: '2030-01-01',
        location: null,
        is_numbered: true,
        fight_count: 2,
        fights: FIGHTS,
      }),
  },
}))

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver
  window.scrollBy = () => {}
  window.matchMedia ??= ((q: string) => ({
    matches: false,
    media: q,
    addEventListener() {},
    removeEventListener() {},
  })) as unknown as typeof window.matchMedia
})
afterEach(() => {
  cleanup()
  localStorage.clear()
})

function Where() {
  return <output data-testid="search">{useLocation().search}</output>
}

// StrictMode as in main.tsx: it runs effects twice on mount, which a card open from the URL must survive.
function renderAt(url: string) {
  render(
    <StrictMode>
      <MemoryRouter initialEntries={[url]}>
        <CalculatorProvider>
          <UpcomingPage />
        </CalculatorProvider>
        <Where />
      </MemoryRouter>
    </StrictMode>,
  )
}

async function openPage() {
  renderAt('/upcoming')
  await userEvent.click(await screen.findByRole('button', { name: /UFC 335: Test/ }))
  await screen.findByText('Alex Pereira')
}

describe('Betting Analytics on the Upcoming page', () => {
  it('is off by default: no picker, no chips, no calculator', async () => {
    await openPage()
    expect(
      screen.getByRole('switch', { name: 'Betting Analytics' }).getAttribute('aria-checked'),
    ).toBe('false')
    expect(screen.queryByRole('combobox', { name: /Strategy/ })).toBeNull()
    expect(screen.queryByLabelText('Toggle EV calculator')).toBeNull()
    expect(screen.queryByText(/Dog hunter/)).toBeNull()
  })

  it('turns on to All strategies with chips, a list per bout, and a strategy view from the list', async () => {
    await openPage()
    await userEvent.click(screen.getByRole('switch', { name: 'Betting Analytics' }))
    expect(localStorage.getItem('betting-analytics')).toBe('on')
    expect(screen.getByLabelText('Toggle EV calculator')).toBeTruthy()
    const picker = screen.getByRole('combobox', { name: /Strategy/ }) as HTMLSelectElement
    expect(picker.value).toBe('all')
    expect(screen.getByText(/Each chip is the best-ranked strategy \(50\+ bets\)/)).toBeTruthy()

    // Pereira at +165 is the Dog hunter's; Pavlovich is the Vegas pick and the model's.
    const chip = await screen.findByRole('button', { name: /Dog hunter/ })
    expect(chip.textContent).toMatch(/^#\d+ Dog hunter \+1$/)
    expect(chip.getAttribute('title')).toBe('Dog hunter (+150 or longer)')
    expect(screen.getByText('No line yet: strategies bet once the odds are in.')).toBeTruthy()

    await userEvent.click(chip)
    const list = screen.getByText('Backing Alex Pereira').closest('div')!.parentElement!
    expect(within(list).getByText('Backing Sergei Pavlovich')).toBeTruthy()
    expect(within(list).getAllByRole('listitem').length).toBeGreaterThan(2)

    await userEvent.click(
      within(list).getByRole('button', { name: /Dog hunter \(\+150 or longer\)/ }),
    )
    expect(picker.value).toBe('dog-hunter')
    expect(
      screen.getByText(
        /Bold: model's pick · BET: this strategy's bet\. Bets 1 of these 2 bouts at \$50 each/,
      ),
    ).toBeTruthy()
    expect(screen.getAllByText('BET')).toHaveLength(2) // one beside the name (sm up), one on the percent row (phone)
    expect(screen.getByText('$50 on Pereira wins $83')).toBeTruthy()
    expect(screen.getByText('No bet: no line yet.')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Open in the builder' }).getAttribute('href')).toBe(
      '/analytics/betting-insights?preset=dog-hunter',
    )
  })

  it('remembers the switch in this browser', async () => {
    localStorage.setItem('betting-analytics', 'on')
    await openPage()
    expect(
      screen.getByRole('switch', { name: 'Betting Analytics' }).getAttribute('aria-checked'),
    ).toBe('true')
    expect(await screen.findByRole('combobox', { name: /Strategy/ })).toBeTruthy()
  })
})

describe('The Upcoming view in the URL', () => {
  const search = () => screen.getByTestId('search').textContent

  it('keeps the open card, the open list and the strategy in the URL', async () => {
    localStorage.setItem('betting-analytics', 'on')
    await openPage()
    expect(search()).toBe('?event=E1')
    await userEvent.click(await screen.findByRole('button', { name: /Dog hunter/ }))
    expect(search()).toBe('?event=E1&list=U1')
    const list = screen.getByText('Backing Alex Pereira').closest('div')!.parentElement!
    await userEvent.click(
      within(list).getByRole('button', { name: /Dog hunter \(\+150 or longer\)/ }),
    )
    expect(search()).toBe('?event=E1&strategy=dog-hunter')
  })

  it('opens a shared link on the same card and list, with Betting Analytics on even where it was left off', async () => {
    renderAt('/upcoming?event=E1&list=U1')
    expect(await screen.findByText('Backing Alex Pereira')).toBeTruthy()
    expect(
      screen.getByRole('switch', { name: 'Betting Analytics' }).getAttribute('aria-checked'),
    ).toBe('true')
    expect(localStorage.getItem('betting-analytics')).toBeNull()
  })

  it('shows the top 5 strategies, every one after "Show all", and the top 5 again after "Show top 5"', async () => {
    renderAt('/upcoming?event=E1&list=U1')
    const chips = await screen.findAllByRole('button', {
      name: /Show the strategies betting this bout/,
    })
    const total = chips.reduce(
      (n, c) => n + 1 + Number(c.getAttribute('aria-label')!.match(/and (\d+) more/)?.[1] ?? 0),
      0,
    )
    const rows = () => screen.getAllByRole('listitem').length
    expect(total).toBeGreaterThan(5)
    expect(rows()).toBeLessThanOrEqual(6)
    await userEvent.click(screen.getByRole('button', { name: `Show all ${total}` }))
    expect(rows()).toBe(total)
    expect(search()).toBe('?event=E1&list=U1&all=1')
    await userEvent.click(screen.getByRole('button', { name: 'Show top 5' }))
    expect(rows()).toBeLessThanOrEqual(6)
    expect(search()).toBe('?event=E1&list=U1')
  })

  it("shows each strategy's record, won-lost", async () => {
    renderAt('/upcoming?event=E1&list=U1')
    const list = (await screen.findByText('Backing Alex Pereira')).closest('div')!.parentElement!
    const row = within(list).getByRole('button', { name: /Dog hunter \(\+150 or longer\)/ })
    // Dog hunter bets the +170 underdogs: 60 bets, the underdog winning 1 in 3.
    expect(row.textContent).toMatch(/20-40 won-lost · won 33% · return /)
    expect(row.textContent).not.toMatch(/luck/)
  })

  it('turning the switch off clears the strategy and the open list', async () => {
    renderAt('/upcoming?event=E1&list=U1&strategy=dog-hunter')
    await userEvent.click(await screen.findByRole('switch', { name: 'Betting Analytics' }))
    expect(search()).toBe('?event=E1')
    expect(
      screen.getByRole('switch', { name: 'Betting Analytics' }).getAttribute('aria-checked'),
    ).toBe('false')
  })
})

describe('Betting Analytics on fight night', () => {
  const live = (
    now: string,
    status: 'upcoming' | 'in_progress' | 'final',
    winner: 'a' | 'b' = 'a',
  ): LiveEvent => ({
    event_id: 'E1',
    event_name: 'UFC 335: Test',
    now,
    state: 'live',
    updates_paused: false,
    provisional: true,
    last_polled_at: now,
    sections: [{ key: 'main', label: 'Main card', starts_at: '2030-01-02T02:00:00Z' }],
    bouts: [
      {
        upcoming_fight_id: 'U1',
        section: 'main',
        fighter_a_name: 'Alex Pereira',
        fighter_b_name: 'Sergei Pavlovich',
        status,
        live_round: status === 'in_progress' ? 2 : null,
        between_rounds: false,
        has_prediction: true,
        note: null,
        result:
          status === 'final'
            ? {
                outcome: 'win',
                winner_side: winner,
                winner_name: winner === 'a' ? 'Alex Pereira' : 'Sergei Pavlovich',
                method: 'KO/TKO',
                end_round: 2,
                end_time: '1:00',
                cross_checked: true,
                corrected_at: null,
                previous: null,
              }
            : null,
      },
    ],
  })
  function renderLive(ev: LiveEvent) {
    localStorage.setItem('betting-analytics', 'on')
    return render(
      <MemoryRouter initialEntries={['/upcoming?strategy=dog-hunter']}>
        <CalculatorProvider>
          <StrategyLensProvider>
            <LiveCard live={ev} fights={[FIGHTS[0]]} />
          </StrategyLensProvider>
        </CalculatorProvider>
      </MemoryRouter>,
    )
  }

  it('shows what the bet pays before the section starts, and locks it once it starts', async () => {
    renderLive(live('2030-01-02T01:59:00Z', 'upcoming'))
    expect(await screen.findByText('$50 on Pereira wins $83')).toBeTruthy()
    cleanup()
    renderLive(live('2030-01-02T02:20:00Z', 'in_progress'))
    expect(await screen.findByText('$50 on Pereira at +165, locked')).toBeTruthy()
  })

  it('hides the bet result with the fight result, and shows it once revealed', async () => {
    renderLive(live('2030-01-02T02:40:00Z', 'final', 'b'))
    expect(await screen.findByText('$50 on Pereira at +165 · result hidden')).toBeTruthy()
    expect(screen.queryByText(/lost/)).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Show result' }))
    expect(screen.getByText('lost $50')).toBeTruthy()
  })
})
