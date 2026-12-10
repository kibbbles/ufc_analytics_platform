import { useEffect, useSyncExternalStore, type RefObject } from 'react'

// How many live cards are on screen right now. The floating chat and
// calculator buttons step aside while any is, so they never sit on a live
// card's buttons (a Show result or Reveal button scrolled under a corner).
let visible = 0
const listeners = new Set<() => void>()

/**
 * Classes for a floating corner button while a live card is on screen. Below
 * 1280px the card reaches the screen's side edges, so the button would sit on
 * its controls; it steps aside unless its own panel is open. A literal width,
 * not max-xl: this project's xl breakpoint is 1440px.
 */
export const STEP_ASIDE =
  'max-[1280px]:pointer-events-none max-[1280px]:invisible max-[1280px]:opacity-0'

function set(delta: number) {
  visible = Math.max(0, visible + delta)
  listeners.forEach(l => l())
}

function subscribe(l: () => void) {
  listeners.add(l)
  return () => {
    listeners.delete(l)
  }
}

/** True while any live card is on screen. */
export function useLiveCardInView(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => visible > 0,
    () => false,
  )
}

/** Count the element as an on-screen live card while it intersects the viewport. */
export function useRegisterLiveCard(ref: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const el = ref.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    let counted = false
    const io = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting !== counted) {
        counted = entry.isIntersecting
        set(counted ? 1 : -1)
      }
    })
    io.observe(el)
    return () => {
      io.disconnect()
      if (counted) set(-1)
    }
  }, [ref])
}
