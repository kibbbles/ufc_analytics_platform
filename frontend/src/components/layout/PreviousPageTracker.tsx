import { useLayoutEffect, useRef } from 'react'
import { useLocation, useNavigationType } from 'react-router-dom'
import { entryKey, previousPage, savePreviousPage } from '@utils/historyEntries'

/**
 * Records, for each history entry, the page before it, so a page's back link
 * can tell whether that page is one step back (see BackLink).
 *
 * A link (PUSH) makes a new entry whose previous page is the one just left,
 * at the address it had then, open cards and all. A change to the same page's
 * address (REPLACE) keeps the entry, so it keeps its previous page. Back and
 * Forward (POP) move between entries already recorded.
 */
export default function PreviousPageTracker() {
  const location = useLocation()
  const navType = useNavigationType()
  const last = useRef<{ key: string; address: string } | null>(null)

  useLayoutEffect(() => {
    const key = entryKey(location)
    const before = last.current
    if (before && before.key !== key) {
      if (navType === 'PUSH') savePreviousPage(key, before.address)
      else if (navType === 'REPLACE') {
        const prev = previousPage(before.key)
        if (prev) savePreviousPage(key, prev)
      }
    }
    last.current = { key, address: location.pathname + location.search }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs per entry and per address; location itself is read whole
  }, [location.key, location.pathname, location.search, navType])

  return null
}
