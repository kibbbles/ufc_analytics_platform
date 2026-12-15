import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

export interface ResultRow {
  label: string
  value: ReactNode
}

interface Props {
  to: string
  /** One-character mark before the matchup (✓, ✗, ~) and its color classes. */
  mark: string
  markClass: string
  title: string
  meta: string
  /** Tags before the event line, like Title or Main event. */
  badges?: ReactNode
  rows: ResultRow[]
}

const MUTED = 'text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]'

/** Classes for the value that should stand out in a row (a correct pick, the winner). */
export const RESULT_EMPHASIS =
  'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'

/**
 * The fight search card: a mark, the matchup, the event line, then labelled
 * rows. Used by the home page's Fight Search and the Betting Insights lists.
 * Centered on wide screens, left-aligned under the mark on phones.
 */
export default function ResultCard({ to, mark, markClass, title, meta, badges, rows }: Props) {
  return (
    <Link
      to={to}
      className="block rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-white dark:bg-[var(--color-surface)] px-4 py-3 hover:border-[var(--color-primary)]/50 active:border-[var(--color-primary)]/50 transition-colors lg:text-center"
    >
      <div className="flex items-start gap-2 mb-1.5 lg:justify-center">
        <span className={`font-mono font-bold text-sm mt-0.5 w-4 shrink-0 ${markClass}`}>
          {mark}
        </span>
        <div className="min-w-0 flex-1 lg:flex-none">
          <p className="text-sm font-semibold leading-tight truncate">{title}</p>
          {badges ? (
            <div className="mt-0.5 flex min-w-0 items-center gap-1.5 lg:justify-center">
              {badges}
              <p className={`min-w-0 truncate text-xs ${MUTED}`}>{meta}</p>
            </div>
          ) : (
            <p className={`text-xs truncate ${MUTED}`}>{meta}</p>
          )}
        </div>
      </div>
      <div className="ml-6 space-y-0.5 lg:ml-0">
        {rows.map(r => (
          <p key={r.label} className={`text-xs ${MUTED}`}>
            <span className="w-16 inline-block">{r.label}</span>
            {r.value}
          </p>
        ))}
      </div>
    </Link>
  )
}
