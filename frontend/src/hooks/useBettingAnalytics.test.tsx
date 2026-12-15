// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, renderHook } from '@testing-library/react'
import {
  BETTING_ANALYTICS_KEY,
  readBettingAnalytics,
  useBettingAnalytics,
} from './useBettingAnalytics'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  localStorage.clear()
})

describe('useBettingAnalytics', () => {
  it('is off for a new visitor', () => {
    const { result } = renderHook(() => useBettingAnalytics())
    expect(result.current[0]).toBe(false)
  })

  it('remembers the choice in this browser and keeps every user of it in step', () => {
    const one = renderHook(() => useBettingAnalytics())
    const two = renderHook(() => useBettingAnalytics())
    act(() => one.result.current[1](true))
    expect(localStorage.getItem(BETTING_ANALYTICS_KEY)).toBe('on')
    expect(two.result.current[0]).toBe(true)
    act(() => two.result.current[1](false))
    expect(one.result.current[0]).toBe(false)
    expect(localStorage.getItem(BETTING_ANALYTICS_KEY)).toBe('off')
  })

  it('follows a change made in another tab', () => {
    const { result } = renderHook(() => useBettingAnalytics())
    localStorage.setItem(BETTING_ANALYTICS_KEY, 'on')
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: BETTING_ANALYTICS_KEY }))
    })
    expect(result.current[0]).toBe(true)
  })

  it('is off when storage is blocked, and still switches for this page view', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    expect(readBettingAnalytics()).toBe(false)
    const { result } = renderHook(() => useBettingAnalytics())
    expect(result.current[0]).toBe(false)
    act(() => result.current[1](true))
    expect(result.current[0]).toBe(true)
    act(() => result.current[1](false))
  })
})
