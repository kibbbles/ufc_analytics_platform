import { useStrategyLens } from '@hooks/useStrategyLens'
import { PRIMARY_TEXT } from './styles'

/** The one switch for every betting feature on the Upcoming page: strategy picker, chips and the EV calculator. */
export default function BettingAnalyticsSwitch() {
  const lens = useStrategyLens()
  if (!lens) return null
  const { on, setOn } = lens
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      onClick={() => setOn(!on)}
      className={`inline-flex min-h-11 shrink-0 items-center gap-2.5 whitespace-nowrap text-sm font-semibold ${PRIMARY_TEXT}`}
    >
      Betting Analytics
      <span
        aria-hidden="true"
        className={`relative inline-block h-6 w-10 shrink-0 rounded-full border transition-colors motion-reduce:transition-none ${
          on
            ? 'border-[var(--color-text-primary-light)] bg-[var(--color-text-primary-light)] dark:border-[var(--color-text-primary)] dark:bg-[var(--color-text-primary)]'
            : 'border-[var(--color-border-light)] bg-[var(--color-border-light)] dark:border-[var(--color-border)] dark:bg-[var(--color-border)]'
        }`}
      >
        <span
          className={`absolute top-0.5 h-[18px] w-[18px] rounded-full transition-[left] motion-reduce:transition-none ${
            on
              ? 'left-[18px] bg-white dark:bg-[var(--color-bg)]'
              : 'left-0.5 bg-white dark:bg-[var(--color-surface)]'
          }`}
        />
      </span>
    </button>
  )
}
