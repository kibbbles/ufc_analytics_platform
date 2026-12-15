import type { ReactNode } from 'react'

// Colour meanings are in docs/color-scheme.md. 'live' is for anything happening
// right now; red stays for wrong picks and losses ('danger'), never for live.
type BadgeVariant = 'default' | 'primary' | 'success' | 'warning' | 'danger' | 'live'

interface BadgeProps {
  variant?: BadgeVariant
  children: ReactNode
  className?: string
}

const variantClasses: Record<BadgeVariant, string> = {
  default:
    'bg-[var(--color-surface-high-light)] dark:bg-[var(--color-surface-high)] text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]',
  primary: 'bg-[var(--color-primary)]/15 text-[var(--color-primary)]',
  success:
    'bg-[var(--color-success)]/15 text-[var(--color-success-light)] dark:text-[var(--color-success)]',
  warning:
    'bg-[var(--color-warning)]/15 text-[var(--color-warning-light)] dark:text-[var(--color-warning)]',
  danger:
    'bg-[var(--color-error)]/15 text-[var(--color-error-light)] dark:text-[var(--color-error)]',
  live: 'gap-1.5 bg-[var(--color-accent)]/15 text-[var(--color-accent-light)] dark:text-[var(--color-accent)]',
}

export default function Badge({ variant = 'default', children, className = '' }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium ${variantClasses[variant]} ${className}`}
    >
      {/* A dot as well as the colour, so live never depends on hue alone. */}
      {variant === 'live' && (
        <span aria-hidden="true" className="size-1.5 shrink-0 rounded-full bg-current" />
      )}
      {children}
    </span>
  )
}
