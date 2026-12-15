// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { useEffect } from 'react'
import { act, cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { patchParams, useUrlState, type UrlChanges } from './useUrlState'

afterEach(cleanup)

describe('patchParams', () => {
  it('sets keys and removes null, undefined and empty ones', () => {
    const next = patchParams(new URLSearchParams('a=1&b=2&c=3'), {
      a: 'x',
      b: null,
      c: '',
      d: 4,
      e: undefined,
    })
    expect(next.toString()).toBe('a=x&d=4')
  })
})

let patchRef: ((c: UrlChanges) => void) | null = null
let goRef: ((to: string) => void) | null = null
function Page() {
  const [params, patch] = useUrlState()
  useEffect(() => {
    patchRef = patch
  })
  return <output data-testid="list">{params.get('list') ?? ''}</output>
}
function Where() {
  const go = useNavigate()
  useEffect(() => {
    goRef = go
  })
  const l = useLocation()
  return <output data-testid="where">{l.pathname + l.search}</output>
}
function setup(url: string) {
  render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/upcoming" element={<Page />} />
        <Route path="/other" element={null} />
      </Routes>
      <Where />
    </MemoryRouter>,
  )
}

describe('useUrlState', () => {
  it('writes into the current address, keeping the other keys and readable commas', () => {
    setup('/upcoming?event=E1&strategy=dog-hunter')
    act(() => patchRef!({ list: 'U1', back: 'model,dog' }))
    expect(screen.getByTestId('where').textContent).toBe(
      '/upcoming?event=E1&strategy=dog-hunter&list=U1&back=model,dog',
    )
    expect(screen.getByTestId('list').textContent).toBe('U1')
  })

  it('drops a write that arrives after the page was left', () => {
    setup('/upcoming?event=E1')
    const stale = patchRef!
    act(() => goRef!('/other'))
    act(() => stale({ list: 'U1' }))
    expect(screen.getByTestId('where').textContent).toBe('/other')
  })
})
