// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Link, MemoryRouter, Route, Routes, useLocation, useNavigationType } from 'react-router-dom'
import PreviousPageTracker from '@components/layout/PreviousPageTracker'
import BackLink from './BackLink'

afterEach(() => {
  cleanup()
  sessionStorage.clear()
})

function Where() {
  const l = useLocation()
  return <output data-testid="where">{`${useNavigationType()} ${l.pathname}${l.search}`}</output>
}

function setup(start: string) {
  render(
    <MemoryRouter initialEntries={[start]}>
      <PreviousPageTracker />
      <Routes>
        <Route
          path="/upcoming"
          element={<Link to="/upcoming/fights/F1">Oliveira vs. Lopes</Link>}
        />
        <Route
          path="/analytics/betting-insights"
          element={<Link to="/upcoming/fights/F1">A bet's fight</Link>}
        />
        <Route
          path="/upcoming/fights/:id"
          element={<BackLink to="/upcoming?event=E1">Upcoming</BackLink>}
        />
        <Route
          path="/past/:id"
          element={
            <BackLink back="any" to="/past-event">
              Back
            </BackLink>
          }
        />
        <Route path="/events" element={<Link to="/past/F2">A past fight</Link>} />
      </Routes>
      <Where />
    </MemoryRouter>,
  )
}
const where = () => screen.getByTestId('where').textContent

describe('BackLink', () => {
  it('goes one step back when it names the page before, so it returns as it was left', async () => {
    setup('/upcoming?event=E1&list=U1&strategy=dog-hunter')
    await userEvent.click(screen.getByText('Oliveira vs. Lopes'))
    const link = screen.getByRole('link', { name: '← Upcoming' })
    expect(link.getAttribute('href')).toBe('/upcoming?event=E1') // what a new tab opens
    await userEvent.click(link)
    expect(where()).toBe('POP /upcoming?event=E1&list=U1&strategy=dog-hunter')
  })

  it('opens its own address when the page was opened from a shared link', async () => {
    setup('/upcoming/fights/F1')
    await userEvent.click(screen.getByRole('link', { name: '← Upcoming' }))
    expect(where()).toBe('PUSH /upcoming?event=E1')
  })

  it('opens its own address when the page before is a different page', async () => {
    setup('/analytics/betting-insights?preset=dog-hunter')
    await userEvent.click(screen.getByText("A bet's fight"))
    await userEvent.click(screen.getByRole('link', { name: '← Upcoming' }))
    expect(where()).toBe('PUSH /upcoming?event=E1')
  })

  it('with back="any", goes back to whichever page of the site came before', async () => {
    setup('/events?page=3')
    await userEvent.click(screen.getByText('A past fight'))
    await userEvent.click(screen.getByRole('link', { name: '← Back' }))
    expect(where()).toBe('POP /events?page=3')
  })
})
