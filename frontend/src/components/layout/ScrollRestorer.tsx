import { useEffect, useLayoutEffect, useRef } from 'react'
import { useLocation, useNavigationType } from 'react-router-dom'

const PREFIX = 'scroll:'
/** Stop trying to reach a saved position after this long: whatever is still loading isn't coming. */
const GIVE_UP_MS = 10_000
/** Once at the saved position, keep it while content above it settles for this long. */
const SETTLE_MS = 600

/**
 * The storage key of a history entry. An entry the router made has a unique
 * key; a page loaded straight from its address (a link from elsewhere, a
 * reload) has the key "default", so its address tells those apart.
 */
const entryKey = (l: { key: string; pathname: string; search: string }) =>
  l.key === 'default' ? `default:${l.pathname}${l.search}` : l.key

function read(key: string): number | null {
  try {
    const v = sessionStorage.getItem(PREFIX + key)
    return v == null ? null : Number(v)
  } catch {
    return null
  }
}

function save(key: string, y: number) {
  try {
    sessionStorage.setItem(PREFIX + key, String(Math.round(y)))
  } catch {
    // Storage blocked: Back starts at the top, as before.
  }
}

/**
 * Scroll position per history entry, for the whole site.
 *
 * Back and Forward return to where the page was scrolled. Pages load their
 * data after they render, so the saved position is reapplied as the page grows
 * until it is reached, and kept while content above it settles. Scrolling,
 * a tap or a key press hands control back at once. A new page opens at the
 * top; a change to the same page's address (a card opened, a filter set)
 * leaves the scroll alone.
 */
export default function ScrollRestorer() {
  const location = useLocation()
  const navType = useNavigationType()
  const keyRef = useRef(entryKey(location))
  const pathRef = useRef(location.pathname)

  useLayoutEffect(() => {
    if ('scrollRestoration' in history) history.scrollRestoration = 'manual'
  }, [])

  // Remember the position of the entry on screen as it scrolls.
  useEffect(() => {
    let frame = 0
    const onScroll = () => {
      const key = keyRef.current
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        if (keyRef.current === key) save(key, window.scrollY)
      })
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      window.removeEventListener('scroll', onScroll)
      cancelAnimationFrame(frame)
    }
  }, [])

  useLayoutEffect(() => {
    const samePage = pathRef.current === location.pathname
    const key = entryKey(location)
    keyRef.current = key
    pathRef.current = location.pathname

    if (navType !== 'POP') {
      // A new entry: a new page starts at the top, the same page stays put.
      if (navType === 'PUSH' && !samePage && !location.hash) window.scrollTo(0, 0)
      save(key, window.scrollY)
      return
    }

    const target = read(key)
    if (target == null || target <= 0) return
    return restore(target)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- location.search only matters through entryKey, for "default" entries
  }, [location.key, location.pathname, location.search, location.hash, navType])

  return null
}

/** Scrolls to y as soon as the page is tall enough, and holds it until the page settles or the reader takes over. */
function restore(y: number): () => void {
  let done = false
  let settleTimer: ReturnType<typeof setTimeout> | null = null
  const started = Date.now()

  const stop = () => {
    if (done) return
    done = true
    ro.disconnect()
    clearTimeout(giveUp)
    if (settleTimer) clearTimeout(settleTimer)
    for (const e of USER_EVENTS) window.removeEventListener(e, stop)
  }
  const apply = () => {
    if (done) return
    if (Date.now() - started > GIVE_UP_MS) return stop()
    const max = document.documentElement.scrollHeight - window.innerHeight
    window.scrollTo(0, Math.min(y, max))
    // Reached: keep it while the page settles, then stop.
    if (max >= y - 1) {
      if (settleTimer) clearTimeout(settleTimer)
      settleTimer = setTimeout(stop, SETTLE_MS)
    }
  }

  const ro = new ResizeObserver(apply)
  ro.observe(document.body)
  const giveUp = setTimeout(stop, GIVE_UP_MS)
  for (const e of USER_EVENTS) window.addEventListener(e, stop, { passive: true })
  apply()
  return stop
}

const USER_EVENTS = ['wheel', 'touchstart', 'keydown', 'pointerdown'] as const
