import { useCallback, useEffect, useLayoutEffect, useRef } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'

export type UrlChanges = Record<string, string | number | null | undefined>

/** A copy of the search params with keys set, or removed when the value is null, undefined or ''. */
export function patchParams(prev: URLSearchParams, changes: UrlChanges): URLSearchParams {
  const next = new URLSearchParams(prev)
  for (const [key, value] of Object.entries(changes)) {
    if (value == null || value === '') next.delete(key)
    else next.set(key, String(value))
  }
  return next
}

/**
 * View state kept in the address bar (which card is open, a tab, a filter), so
 * Back, a reload and a shared link all return to the same view.
 *
 * Writes replace the current history entry: opening a card is not a step Back
 * should undo. Each write starts from the location as it is now, not as it was
 * when the caller rendered, so a deferred write never undoes a newer one; a
 * write after the component has gone (the page was left) is dropped.
 */
export function useUrlState() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const location = useLocation()
  const latest = useRef(location)
  const mounted = useRef(false)
  useLayoutEffect(() => {
    latest.current = location
  })
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const patch = useCallback(
    (changes: UrlChanges) => {
      if (!mounted.current) return
      const { pathname, search, hash } = latest.current
      const now = search.replace(/^\?/, '')
      // Commas stay readable in a shared link (back=model,dog); they need no escaping in a query.
      const next = patchParams(new URLSearchParams(now), changes).toString().replace(/%2C/gi, ',')
      if (next === now) return
      navigate(
        { pathname, search: next ? `?${next}` : '', hash },
        { replace: true, preventScrollReset: true },
      )
    },
    [navigate],
  )

  return [params, patch] as const
}

/**
 * Writes a value to the URL at most every `ms`, for state that changes on
 * every keystroke or slider step: browsers throttle a page that rewrites its
 * address many times a second. The last value is always written, `ms` after
 * the change before it.
 */
export function useThrottledUrlWrite(
  patch: (c: UrlChanges) => void,
  changes: UrlChanges,
  ms = 300,
) {
  const key = JSON.stringify(changes)
  const last = useRef(0)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)

  // Runs on the first render too, which tidies a URL into the form the value
  // writes (an unknown preset dropped, say) and otherwise changes nothing.
  useEffect(() => {
    const write = () => {
      last.current = Date.now()
      timer.current = null
      patch(JSON.parse(key) as UrlChanges)
    }
    if (timer.current) clearTimeout(timer.current)
    const wait = last.current + ms - Date.now()
    if (wait <= 0) write()
    else timer.current = setTimeout(write, wait)
  }, [key, ms, patch])

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current)
    },
    [],
  )
}
