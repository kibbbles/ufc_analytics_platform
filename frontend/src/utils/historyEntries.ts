/**
 * What each history entry of the site is, kept in sessionStorage so it
 * survives a reload of the tab: the scroll position (ScrollRestorer) and the
 * page the reader came from (PreviousPageTracker, BackLink).
 */

/**
 * The storage key of a history entry. An entry the router made has a unique
 * key; a page loaded straight from its address (a link from elsewhere, a
 * reload) has the key "default", so its address tells those apart.
 */
export const entryKey = (l: { key: string; pathname: string; search: string }) =>
  l.key === 'default' ? `default:${l.pathname}${l.search}` : l.key

function get(name: string): string | null {
  try {
    return sessionStorage.getItem(name)
  } catch {
    return null
  }
}

function set(name: string, value: string) {
  try {
    sessionStorage.setItem(name, value)
  } catch {
    // Storage blocked: positions and back links fall back to plain behaviour.
  }
}

export function readScroll(key: string): number | null {
  const v = get(`scroll:${key}`)
  return v == null ? null : Number(v)
}

export function saveScroll(key: string, y: number) {
  set(`scroll:${key}`, String(Math.round(y)))
}

/** The address (path and query) of the entry before this one in the tab's history, or null when the visit started here. */
export function previousPage(key: string): string | null {
  return get(`prev:${key}`)
}

export function savePreviousPage(key: string, address: string) {
  set(`prev:${key}`, address)
}
