/**
 * The Betting Analytics switch: off by default, remembered per browser.
 *
 * Off hides every betting feature on the Upcoming page, the strategy chips and
 * the odds calculator alike. Every component using the hook sees the same value,
 * and a change in another tab of the same browser follows along.
 */
import { useCallback, useSyncExternalStore } from 'react'

export const BETTING_ANALYTICS_KEY = 'betting-analytics'

const listeners = new Set<() => void>()
// Used only when storage throws, so the switch still works until the page reloads.
let memory: boolean | null = null

/** The saved setting; off when nothing is saved or storage is unavailable (a private window, blocked site data). */
export function readBettingAnalytics(): boolean {
  try {
    return localStorage.getItem(BETTING_ANALYTICS_KEY) === 'on'
  } catch {
    return false
  }
}

/** Saves the setting and tells every component using it. Still switches for this page view if storage fails. */
export function writeBettingAnalytics(on: boolean) {
  try {
    localStorage.setItem(BETTING_ANALYTICS_KEY, on ? 'on' : 'off')
    memory = null
  } catch {
    memory = on
  }
  listeners.forEach((l) => l())
}

function snapshot(): boolean {
  return memory ?? readBettingAnalytics()
}

function subscribe(onChange: () => void) {
  listeners.add(onChange)
  const onStorage = (e: StorageEvent) => {
    if (e.key === BETTING_ANALYTICS_KEY || e.key === null) onChange()
  }
  window.addEventListener('storage', onStorage)
  return () => {
    listeners.delete(onChange)
    window.removeEventListener('storage', onStorage)
  }
}

export function useBettingAnalytics(): [on: boolean, setOn: (on: boolean) => void] {
  const on = useSyncExternalStore(subscribe, snapshot, () => false)
  const setOn = useCallback((next: boolean) => writeBettingAnalytics(next), [])
  return [on, setOn]
}
