import type { MouseEvent, ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { entryKey, previousPage } from '@utils/historyEntries'

interface Props {
  /** Where the link goes when the page it names is not one step back: a shared link, or a page reached another way. */
  to: string
  /**
   * Whether the page one step back is the one this link names. By default, the
   * same path as `to`, ignoring the query; `'any'` accepts any page of the site.
   */
  back?: 'any' | ((pathname: string) => boolean)
  children: ReactNode
}

/**
 * The "←" link at the top of a detail page. When the page it names is one
 * step back in the tab's history, it does what the browser's Back does, so
 * that page returns as it was left: the same card open, the same filters,
 * the same scroll. Otherwise it opens `to`.
 */
export default function BackLink({ to, back, children }: Props) {
  const location = useLocation()
  const navigate = useNavigate()

  // Decided on the click, not while rendering: the page before is recorded
  // just after this page renders (PreviousPageTracker).
  const onClick = (e: MouseEvent<HTMLAnchorElement>) => {
    // A new tab or window (modifier keys, middle click) opens `to`, since it has no history to go back to.
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey)
      return
    const prev = previousPage(entryKey(location))?.split('?')[0]
    if (prev == null) return
    const named = back === 'any' || (back ? back(prev) : prev === to.split('?')[0])
    if (!named) return
    e.preventDefault()
    navigate(-1)
  }

  return (
    <Link
      to={to}
      onClick={onClick}
      className="mb-4 inline-flex min-h-11 items-center gap-1 text-sm text-[var(--color-text-secondary-light)] transition-colors hover:text-[var(--color-primary)] active:text-[var(--color-primary)] dark:text-[var(--color-text-secondary)]"
    >
      ← {children}
    </Link>
  )
}
