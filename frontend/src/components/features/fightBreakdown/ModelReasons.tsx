import { useUrlState } from '@hooks/useUrlState'
import type { ModelExplanation } from '@t/api'
import { surname } from '@utils/fightSides'

interface Props {
  explanation: ModelExplanation | null
  note: string | null
  nameA: string
  nameB: string
  /** Stored surnames (fighter_details "LAST"), when the fighters are in the DB. */
  lastNameA?: string | null
  lastNameB?: string | null
  /** The bout is over: headings say what the model leaned, not leans. */
  past?: boolean
}

interface Row {
  key: string
  label: string
  sub: string
  value: number
}

/** Smaller than this rounds to 0.00 and favors nobody. */
const ZERO = 0.0005
/** Room past the longest bar for its number: the 6px gap plus "0.00" in text-xs mono. */
const LABEL_ROOM = 40

function groupRows(e: ModelExplanation): Row[] {
  const groups = new Map<string, { value: number; n: number }>()
  for (const item of e.items) {
    const g = groups.get(item.group) ?? { value: 0, n: 0 }
    groups.set(item.group, { value: g.value + item.value, n: g.n + 1 })
  }
  return [...groups.entries()]
    .map(([group, g]) => ({
      key: group,
      label: group,
      sub: `${g.n} ${g.n === 1 ? 'input' : 'inputs'}`,
      value: g.value,
    }))
    .sort((a, b) => Math.abs(b.value) - Math.abs(a.value))
}

function Bar({ row, max, lastA, lastB }: { row: Row; max: number; lastA: string; lastB: string }) {
  const towardA = row.value > 0
  // The longest bar ends LABEL_ROOM short of the edge, so its number always
  // fits beside it, whatever the screen width.
  const width = `calc((50% - ${LABEL_ROOM}px) * ${(Math.abs(row.value) / max).toFixed(4)})`
  const shown = Math.abs(row.value) < ZERO ? '0' : Math.abs(row.value).toFixed(2)
  return (
    <div
      className="grid grid-cols-1 gap-1 sm:grid-cols-[170px_minmax(0,1fr)] sm:items-center sm:gap-3"
      title={`${row.label}: ${Math.abs(row.value).toFixed(3)} toward ${towardA ? lastA : lastB}`}
    >
      <span className="text-xs leading-tight text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
        {row.label}{' '}
        <span className="text-xs text-[var(--color-text-muted)] sm:block">{row.sub}</span>
      </span>
      <div className="relative h-4">
        <span
          aria-hidden="true"
          className="absolute -top-1 -bottom-1 left-1/2 border-l border-[var(--color-text-muted)]"
        />
        {shown !== '0' && (
          <span
            aria-hidden="true"
            className={`absolute top-0.5 h-3 ${towardA ? 'right-1/2 rounded-l bg-[var(--color-fighter-a)]' : 'left-1/2 rounded-r bg-[var(--color-fighter-b)]'}`}
            style={{ width }}
          />
        )}
        <span
          className="absolute top-0 whitespace-nowrap font-mono text-xs tabular-nums text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]"
          style={
            towardA
              ? { right: `calc(50% + ${width} + 6px)` }
              : { left: `calc(50% + ${width} + 6px)` }
          }
        >
          {shown}
          <span className="sr-only"> toward {towardA ? lastA : lastB}</span>
        </span>
      </div>
    </div>
  )
}

export default function ModelReasons({
  explanation: e,
  note,
  nameA,
  nameB,
  lastNameA,
  lastNameB,
  past = false,
}: Props) {
  // ?inputs=all, so Back to the fight keeps every input showing.
  const [params, patch] = useUrlState()
  const showAll = params.get('inputs') === 'all'
  const lastA = surname(nameA, lastNameA)
  const lastB = surname(nameB, lastNameB)

  if (!e) {
    return (
      <section className="flex min-w-0 flex-col gap-2 rounded-lg border border-[var(--color-border-light)] bg-[var(--color-surface-light)] px-4 py-5 dark:border-[var(--color-border)] dark:bg-[var(--color-surface)] sm:px-5">
        <h2 className="type-section-title text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
          {past ? 'Why the model leaned the way it did' : 'Why the model leans the way it does'}
        </h2>
        <p className="text-xs text-[var(--color-text-muted)]">
          {note ?? 'No breakdown for this bout.'}
        </p>
      </section>
    )
  }

  const aLeads = e.total >= 0
  const leader = aLeads ? lastA : lastB
  const other = aLeads ? lastB : lastA
  const forLeader = e.items.filter(i => (aLeads ? i.value >= ZERO : i.value <= -ZERO))
  const forOther = e.items.filter(i => (aLeads ? i.value <= -ZERO : i.value >= ZERO))
  const weightLeader = forLeader.reduce((s, i) => s + Math.abs(i.value), 0)
  const weightOther = forOther.reduce((s, i) => s + Math.abs(i.value), 0)
  const biggest = forLeader[0]
  const biggestShare = biggest ? Math.abs(biggest.value) / weightLeader : 0
  const imputed = e.items.filter(i => i.imputed).length
  const leaderProb = aLeads ? e.win_prob_a : 1 - e.win_prob_a

  const groups = groupRows(e)
  const rows: Row[] = showAll
    ? e.items.map(i => ({ key: i.feature, label: i.label, sub: i.group, value: i.value }))
    : groups
  // The longest bar fills its half up to LABEL_ROOM (see Bar).
  const max = Math.max(...rows.map(r => Math.abs(r.value)), ZERO)

  return (
    <section className="flex min-w-0 flex-col gap-4 rounded-lg border border-[var(--color-border-light)] bg-[var(--color-surface-light)] px-4 py-5 dark:border-[var(--color-border)] dark:bg-[var(--color-surface)] sm:px-5">
      <div>
        <h2 className="type-section-title text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
          Why the model {past ? 'leaned' : 'leans'} {leader}
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
          {forLeader.length} inputs favor {leader} and {forOther.length} favor {other}. By weight{' '}
          {leader}'s side adds up to{' '}
          <span className="font-mono tabular-nums">{weightLeader.toFixed(2)}</span>, against{' '}
          <span className="font-mono tabular-nums">{weightOther.toFixed(2)}</span> for {other}.
          {biggest && biggestShare >= 0.4 && (
            <>
              {' '}
              {biggest.label} alone is {Math.round(biggestShare * 100)}% of {leader}'s side.
            </>
          )}
        </p>
      </div>

      <div className="grid grid-cols-1 gap-1 text-xs text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)] sm:grid-cols-[170px_minmax(0,1fr)] sm:gap-3">
        <span className="hidden sm:block" />
        <div className="flex justify-between">
          <span className="flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className="h-2.5 w-2.5 rounded-sm bg-[var(--color-fighter-a)]"
            />
            ← {lastA}
          </span>
          <span className="flex items-center gap-1.5">
            {lastB} →
            <span
              aria-hidden="true"
              className="h-2.5 w-2.5 rounded-sm bg-[var(--color-fighter-b)]"
            />
          </span>
        </div>
      </div>

      <div className="flex flex-col gap-2.5 sm:gap-2">
        {rows.map(row => (
          <Bar key={row.key} row={row} max={max} lastA={lastA} lastB={lastB} />
        ))}
      </div>

      <p className="border-t border-[var(--color-border-light)] pt-3 text-xs text-[var(--color-text-primary-light)] dark:border-[var(--color-border)] dark:text-[var(--color-text-primary)]">
        <span className="font-semibold">Sum</span>{' '}
        <span className="font-mono tabular-nums">{Math.abs(e.total).toFixed(2)}</span> toward{' '}
        {leader}, published as a{' '}
        <span className="font-mono tabular-nums">{(leaderProb * 100).toFixed(1)}%</span> win chance.
      </p>

      <button
        type="button"
        onClick={() => patch({ inputs: showAll ? null : 'all' })}
        aria-pressed={showAll}
        className="min-h-11 self-start rounded-md border border-[var(--color-border-light)] px-3.5 text-xs font-medium text-[var(--color-text-primary-light)] transition-colors hover:border-[var(--color-primary)] active:border-[var(--color-primary)] dark:border-[var(--color-border)] dark:text-[var(--color-text-primary)]"
      >
        {showAll ? `Show the ${groups.length} groups` : `Show all ${e.items.length} inputs`}
      </button>

      <p className="text-xs leading-relaxed text-[var(--color-text-muted)]">
        Each bar is the input's weight times the gap between the two fighters, in log-odds, and the
        bars add up to the prediction. Some inputs overlap, so one can point the odd way on its own:
        read the groups first.
        {imputed > 0 &&
          ` ${imputed} ${imputed === 1 ? 'input was' : 'inputs were'} missing and count as zero.`}
      </p>
    </section>
  )
}
