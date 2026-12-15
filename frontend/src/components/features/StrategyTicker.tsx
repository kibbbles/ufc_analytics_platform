import type { CSSProperties } from 'react'
import { SMALL_SAMPLE, roiLabel, type Summary } from '@utils/betting'

interface Props {
  /** Best return first. */
  ranked: (Summary & { name: string })[]
  onSelect: (name: string) => void
}

/**
 * Every strategy scrolling past with its return. Hover or focus pauses it;
 * tapping one loads it into the builder. With reduced motion it stands still
 * and scrolls sideways instead.
 */
export function StrategyTicker({ ranked, onSelect }: Props) {
  const doubled = [...ranked, ...ranked] // two copies loop seamlessly at -50%
  return (
    <div
      role="group"
      aria-label="Strategies ranked by return"
      className="group overflow-hidden border-y border-[var(--color-border-light)] dark:border-[var(--color-border)] motion-reduce:overflow-x-auto"
    >
      <div
        className="flex w-max gap-8 animate-[ticker_var(--ticker-dur)_linear_infinite] group-hover:[animation-play-state:paused] group-focus-within:[animation-play-state:paused] motion-reduce:animate-none"
        style={{ '--ticker-dur': `${ranked.length * 3}s` } as CSSProperties}
      >
        {doubled.map((s, i) => (
          <button
            key={i}
            type="button"
            onClick={() => onSelect(s.name)}
            // The second copy only closes the loop: keep it out of the tab order and screen readers.
            tabIndex={i < ranked.length ? 0 : -1}
            aria-hidden={i >= ranked.length || undefined}
            className="group/item flex min-h-11 items-center gap-2 whitespace-nowrap text-xs text-[var(--color-text-muted)]"
          >
            {i % ranked.length === 0 && (
              <span className="type-badge text-[var(--color-primary)]">Best</span>
            )}
            <span className="group-hover/item:underline group-active/item:underline group-hover/item:text-[var(--color-text-primary-light)] dark:group-hover/item:text-[var(--color-text-primary)]">
              {s.name}
            </span>
            <span
              className={`font-mono font-semibold tabular-nums ${s.roi >= 0 ? 'text-[var(--color-success-light)] dark:text-[var(--color-success)]' : 'text-[var(--color-error-light)] dark:text-[var(--color-error)]'}`}
            >
              {roiLabel(s.roi)}
            </span>
            <span>
              {s.bets} bets · {s.wins} wins{s.bets < SMALL_SAMPLE ? ' · small sample' : ''}
            </span>
            <span
              className="text-[var(--color-border-light)] dark:text-[var(--color-border)]"
              aria-hidden="true"
            >
              ·
            </span>
          </button>
        ))}
      </div>
      <style>{`@keyframes ticker { to { transform: translateX(-50%) } }`}</style>
    </div>
  )
}
