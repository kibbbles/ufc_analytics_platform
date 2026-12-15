// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router-dom'
import StrategyBoard from './StrategyBoard'
import { DEFAULT_STRATEGY, type Ranked } from '@utils/betting'

afterEach(cleanup)

let rank = 0
const row = (name: string, bets: number, wins: number, profit: number): Ranked => ({
  id: name.toLowerCase().replace(/ /g, '-'),
  name,
  chip: name,
  strategy: DEFAULT_STRATEGY,
  rank: ++rank,
  bets,
  wins,
  profit,
  roi: profit / (bets * 50),
  favProfit: 0,
  biggestWin: 0,
  worstSkid: 0,
  luck: 0,
})

const RANKED = [
  row('Steady', 300, 120, 900), // 40% win rate, +6.0%
  row('Chalky', 200, 140, -400), // 70%, -4.0%
  row('Lucky few', 10, 9, 600), // 90%, +120%
  row('Few', 40, 20, -100), // 50%, -5.0%
]

function Where() {
  return <output data-testid="search">{useLocation().search}</output>
}
const search = () => screen.getByTestId('search').textContent

function setup(url = '/betting?tab=board') {
  render(
    <MemoryRouter initialEntries={[url]}>
      <StrategyBoard ranked={RANKED} fights={400} onLoad={vi.fn()} />
      <Where />
    </MemoryRouter>,
  )
  return userEvent.setup()
}

/** The table's rows top to bottom: each strategy's name, or "heading" for the small-sample heading. */
const order = () =>
  screen
    .getAllByRole('row')
    .slice(1)
    .map(r => r.querySelector('td button')?.textContent ?? 'heading')
const header = (name: string) => screen.getByRole('columnheader', { name: new RegExp(name) })

describe('StrategyBoard sorting', () => {
  it('opens on return, best first, with small samples below', () => {
    setup()
    expect(order()).toEqual(['Steady', 'Chalky', 'heading', 'Lucky few', 'Few'])
    expect(header('Return').getAttribute('aria-sort')).toBe('descending')
    expect(header('Record').getAttribute('aria-sort')).toBeNull()
  })

  it('sorts by win rate from the keyboard, reverses on a second press, and keeps it in the URL', async () => {
    const user = setup()
    within(header('Record')).getByRole('button').focus()
    await user.keyboard('{Enter}')
    expect(header('Record').getAttribute('aria-sort')).toBe('descending')
    expect(order()).toEqual(['Chalky', 'Steady', 'heading', 'Lucky few', 'Few'])
    expect(search()).toBe('?tab=board&sort=record')

    await user.keyboard(' ')
    expect(header('Record').getAttribute('aria-sort')).toBe('ascending')
    expect(order()).toEqual(['Steady', 'Chalky', 'heading', 'Few', 'Lucky few'])
    expect(search()).toBe('?tab=board&sort=record&dir=asc')
  })

  it('opens a shared link on the same view, and drops the sort from the URL back at the default', async () => {
    const user = setup('/betting?tab=board&sort=return&dir=asc')
    expect(header('Return').getAttribute('aria-sort')).toBe('ascending')
    expect(order()).toEqual(['Chalky', 'Steady', 'heading', 'Few', 'Lucky few'])
    await user.click(within(header('Return')).getByRole('button'))
    expect(search()).toBe('?tab=board')
  })
})
