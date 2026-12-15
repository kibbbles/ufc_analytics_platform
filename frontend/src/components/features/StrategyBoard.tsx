import { Fragment, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  BOARD_DEFAULT,
  DEFAULT_STAKE,
  PRESETS,
  SMALL_SAMPLE,
  money,
  readBoardSort,
  roiLabel,
  sortBoard,
  type BoardSort,
  type Ranked,
  type SortDir,
} from '@utils/betting'

const UP = 'text-[var(--color-success-light)] dark:text-[var(--color-success)]'
const DOWN = 'text-[var(--color-error-light)] dark:text-[var(--color-error)]'
const SUB = 'text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]'
const STRONG = 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
const BORDER = 'border-[var(--color-border-light)] dark:border-[var(--color-border)]'

/**
 * Record fits beside the other columns from 360px wide. Narrower, it shows only
 * while it is the sort, so the rows' order always has its column on screen.
 */
const NARROW_HIDDEN = 'hidden min-[360px]:table-cell'

const COLUMNS: { by: BoardSort; label: string; always: boolean }[] = [
  { by: 'bets', label: 'Bets', always: true },
  { by: 'record', label: 'Record', always: false },
  { by: 'profit', label: 'Profit', always: true },
  { by: 'return', label: 'Return', always: true },
]

/** The order in words, for the intro and the small-sample heading. */
const ORDER_WORDS: Record<BoardSort, Record<SortDir, string>> = {
  bets: { desc: 'most bets first', asc: 'fewest bets first' },
  record: { desc: 'best win rate first', asc: 'worst win rate first' },
  profit: { desc: 'most profit first', asc: 'least profit first' },
  return: { desc: 'best return first', asc: 'worst return first' },
}

interface Props {
  ranked: Ranked[]
  fights: number
  /** Loads a preset into the builder, by id. */
  onLoad: (id: string) => void
}

export default function StrategyBoard({ ranked, fights, onLoad }: Props) {
  const [params, setParams] = useSearchParams()
  const { by, dir } = readBoardSort(params)
  const rows = useMemo(() => sortBoard(ranked, by, dir), [ranked, by, dir])

  // A new column starts best first (every column reads higher-is-better); the same one reverses.
  const sortBy = (col: BoardSort) => {
    const next: SortDir = col === by && dir === 'desc' ? 'asc' : 'desc'
    setParams(
      p => {
        const n = new URLSearchParams(p)
        if (col === BOARD_DEFAULT.by && next === BOARD_DEFAULT.dir) {
          n.delete('sort')
          n.delete('dir')
        } else {
          n.set('sort', col)
          if (next === 'asc') n.set('dir', 'asc')
          else n.delete('dir')
        }
        return n
      },
      { replace: true },
    )
  }

  const order = ORDER_WORDS[by][dir]

  return (
    <>
      <p className={`mb-2.5 text-sm ${SUB}`}>
        {PRESETS.length} common strategies, chosen before looking at any results, not every
        combination. Each runs over all {fights} fights at ${DEFAULT_STAKE} a bet from $1,000,{' '}
        {order}, and stops betting if it runs out of money. Only strategies with {SMALL_SAMPLE}+
        bets are ranked. With this many, a few land near the top by luck alone. Tap a strategy to
        open it in the builder.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">
            Common betting strategies, {order}. Column headers sort the table.
          </caption>
          <thead>
            <tr className={`border-b ${BORDER} text-xs ${SUB}`}>
              <th scope="col" className="px-1 py-2 text-left font-semibold sm:px-2">
                Strategy
              </th>
              {COLUMNS.map(c => {
                const active = c.by === by
                return (
                  <th
                    key={c.by}
                    scope="col"
                    aria-sort={active ? (dir === 'asc' ? 'ascending' : 'descending') : undefined}
                    className={`p-0 text-right font-semibold ${c.always || active ? '' : NARROW_HIDDEN}`}
                  >
                    <button
                      type="button"
                      onClick={() => sortBy(c.by)}
                      className={`inline-flex min-h-11 w-full items-center justify-end gap-1 rounded-sm px-1 font-semibold hover:text-[var(--color-text-primary-light)] focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--color-text-primary-light)] active:text-[var(--color-text-primary-light)] dark:hover:text-[var(--color-text-primary)] dark:focus-visible:outline-[var(--color-text-primary)] dark:active:text-[var(--color-text-primary)] sm:px-2 ${
                        active ? STRONG : ''
                      }`}
                    >
                      <SortArrow dir={active ? dir : null} />
                      {c.label}
                    </button>
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <Fragment key={r.id}>
                {r.bets < SMALL_SAMPLE && (i === 0 || rows[i - 1].bets >= SMALL_SAMPLE) && (
                  <tr>
                    <th
                      colSpan={5}
                      scope="colgroup"
                      className={`border-b px-1 pt-6 pb-2 text-left text-xs font-semibold sm:px-2 ${BORDER} ${SUB}`}
                    >
                      Fewer than {SMALL_SAMPLE} bets: too few to rank, {order}
                    </th>
                  </tr>
                )}
                <tr className={`border-b ${BORDER}`}>
                  <td className="text-left">
                    <button
                      type="button"
                      onClick={() => onLoad(r.id)}
                      className="min-h-11 w-full px-1 py-2 text-left hover:underline active:underline sm:px-2"
                    >
                      {r.name}
                    </button>
                  </td>
                  <td className="px-1 py-2 text-right font-mono tabular-nums sm:px-2">{r.bets}</td>
                  <td
                    className={`px-1 py-2 text-right font-mono tabular-nums sm:px-2 ${by === 'record' ? '' : NARROW_HIDDEN}`}
                  >
                    {r.wins}-{r.bets - r.wins}
                  </td>
                  <td
                    className={`px-1 py-2 text-right font-mono tabular-nums sm:px-2 ${r.profit >= 0 ? UP : DOWN}`}
                  >
                    {money(r.profit, true)}
                  </td>
                  <td
                    className={`px-1 py-2 text-right font-mono tabular-nums sm:px-2 ${r.roi >= 0 ? UP : DOWN}`}
                  >
                    {roiLabel(r.roi)}
                  </td>
                </tr>
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2.5 text-xs text-[var(--color-text-muted)]">
        With a few hundred bets, the top spot changes often. Each strategy&apos;s verdict in the
        builder says whether it&apos;s beyond normal luck.
      </p>
    </>
  )
}

/** Down for best first (descending), up for ascending; an empty slot of the same width when not sorted, so labels don't shift. */
function SortArrow({ dir }: { dir: SortDir | null }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 10 10"
      className={`size-2.5 shrink-0 ${dir ? '' : 'invisible'}`}
    >
      <path d={dir === 'asc' ? 'M5 2 9 8H1z' : 'M5 8 1 2h8z'} fill="currentColor" />
    </svg>
  )
}
