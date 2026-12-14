import { useEffect, useState } from 'react'

/** Below this the floating buttons sit over the page's single column. */
const PHONE = '(max-width: 767px)'
/** Ignore jitter: a direction counts only after this many pixels. */
const THRESHOLD = 8

/**
 * Whether the reader is scrolling down a phone-width page, past the top.
 * The floating calculator and chat buttons step aside then, so they never sit
 * over the text being read, and come back on the first scroll up or at the
 * end of the page.
 */
export function useScrollingDown(): boolean {
  const [down, setDown] = useState(false)
  useEffect(() => {
    const phone = window.matchMedia?.(PHONE)
    let last = window.scrollY
    const onScroll = () => {
      const y = window.scrollY
      if (Math.abs(y - last) < THRESHOLD) return
      // At the end of the page they come back: the page leaves room for them there (Layout's pb-24).
      const atEnd = y + window.innerHeight >= document.documentElement.scrollHeight - 2
      setDown(Boolean(phone?.matches) && y > last && y > 80 && !atEnd)
      last = y
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  return down
}

/** Hides a floating button while it steps aside; motion is the existing opacity fade. */
export const SCROLL_ASIDE = 'pointer-events-none invisible opacity-0'
