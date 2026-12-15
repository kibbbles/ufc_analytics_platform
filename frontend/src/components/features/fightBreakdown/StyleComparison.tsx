import type { StyleAxis, StyleProfile } from '@t/api'
import { surname } from '@utils/fightSides'
import { formatDate } from '@utils/format'

interface Props {
  profile: StyleProfile | null
  note: string | null
  nameA: string
  nameB: string
  /** Stored surnames (fighter_details "LAST"), when the fighters are in the DB. */
  lastNameA?: string | null
  lastNameB?: string | null
  /** Bout date of a past fight (null if unknown). The percentiles count only fights before it. */
  asOf?: string | null
}

const SIZE = { w: 420, h: 340, cx: 210, cy: 170, r: 108 }
const RINGS = [25, 50, 75, 100]

function ordinal(n: number): string {
  const rem = n % 100
  const suffix =
    rem > 10 && rem < 14
      ? 'th'
      : (({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th')
  return `${n}${suffix}`
}

function point(i: number, n: number, radius: number): [number, number] {
  const angle = -Math.PI / 2 + (i * 2 * Math.PI) / n
  return [SIZE.cx + radius * Math.cos(angle), SIZE.cy + radius * Math.sin(angle)]
}

/** A missing axis is skipped, so the shape joins its neighbours instead of dropping to 0. */
function polygon(axes: StyleAxis[], key: 'pct_a' | 'pct_b'): string {
  return axes
    .map((ax, i) => (ax[key] == null ? null : point(i, axes.length, (SIZE.r * ax[key]) / 100)))
    .filter((p): p is [number, number] => p != null)
    .map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`)
    .join(' ')
}

function AxisLabel({ i, n, text }: { i: number; n: number; text: string }) {
  const angle = -Math.PI / 2 + (i * 2 * Math.PI) / n
  const [x, y] = point(i, n, SIZE.r + 12)
  const cos = Math.cos(angle)
  const sin = Math.sin(angle)
  const anchor = cos > 0.25 ? 'start' : cos < -0.25 ? 'end' : 'middle'
  // Two-word labels stack, so they stay inside the chart at phone width,
  // where the chart scales to about 0.76 and 16px renders at about 12px.
  const lines = text.split(' ')
  const lineHeight = 18
  const top =
    sin < -0.5
      ? y - lineHeight * (lines.length - 1) - 4
      : sin > 0.5
        ? y + 14
        : y + 5 - (lineHeight * (lines.length - 1)) / 2
  return (
    <text
      x={x}
      y={top}
      textAnchor={anchor}
      className="fill-[var(--color-text-secondary-light)] text-base dark:fill-[var(--color-text-secondary)]"
    >
      {lines.map((line, k) => (
        <tspan key={line} x={x} dy={k === 0 ? 0 : lineHeight}>
          {line}
        </tspan>
      ))}
    </text>
  )
}

function Swatch({ side }: { side: 'a' | 'b' }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block h-3 w-3 shrink-0 rounded-[3px] ${side === 'a' ? 'bg-[var(--color-fighter-a)]' : 'bg-[var(--color-fighter-b)]'}`}
    />
  )
}

function cell(value: string | null, pct: number | null) {
  if (value == null || pct == null)
    return <span className="text-[var(--color-text-muted)]">N/A</span>
  return (
    <>
      {value}
      <span className="block text-xs text-[var(--color-text-muted)]">{ordinal(pct)}</span>
    </>
  )
}

export default function StyleComparison({
  profile,
  note,
  nameA,
  nameB,
  lastNameA,
  lastNameB,
  asOf,
}: Props) {
  const lastA = surname(nameA, lastNameA)
  const lastB = surname(nameB, lastNameB)
  // With neither fighter ranked, an empty chart and a column of N/As say nothing the notes don't.
  const anyRanked = profile != null && (profile.note_a == null || profile.note_b == null)

  return (
    <section className="flex min-w-0 flex-col gap-3 rounded-lg border border-[var(--color-border-light)] bg-[var(--color-surface-light)] px-4 py-5 dark:border-[var(--color-border)] dark:bg-[var(--color-surface)] sm:px-5">
      <div>
        <h2 className="type-section-title text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
          Style comparison
        </h2>
        {profile ? (
          <p className="mt-1 text-xs text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
            {asOf !== undefined ? (
              <>
                Going into this bout{asOf ? ` on ${formatDate(asOf)}` : ''}: percentile among{' '}
                {profile.population} active {profile.weight_class.toLowerCase()} fighters (
                {profile.min_fights}+ UFC fights at the weight, fought in the {profile.active_years}{' '}
                years before). Counts only fights before the bout. This is how they fought, not what
                the model weighed.
              </>
            ) : (
              <>
                Percentile among {profile.population} active {profile.weight_class.toLowerCase()}{' '}
                fighters ({profile.min_fights}+ UFC fights at the weight, fought in the last{' '}
                {profile.active_years} years). This is how they fight, not what the model weighed.
              </>
            )}
          </p>
        ) : (
          <p className="mt-1 text-xs text-[var(--color-text-muted)]">
            {note ?? 'No style comparison for this bout.'}
          </p>
        )}
      </div>

      {profile && (
        <>
          <ul className="flex flex-col gap-1 text-xs text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)] sm:flex-row sm:flex-wrap sm:gap-x-5">
            <li className="flex items-center gap-2">
              <Swatch side="a" />
              {nameA}
              {profile.note_a && (
                <span className="text-[var(--color-text-muted)]">· {profile.note_a}</span>
              )}
            </li>
            <li className="flex items-center gap-2">
              <Swatch side="b" />
              {nameB}
              {profile.note_b && (
                <span className="text-[var(--color-text-muted)]">· {profile.note_b}</span>
              )}
            </li>
          </ul>

          {anyRanked && (
            <>
              <svg
                viewBox={`0 0 ${SIZE.w} ${SIZE.h}`}
                className="mx-auto block h-auto w-full max-w-[460px]"
                role="img"
                aria-label={`Style percentiles for ${nameA} and ${nameB}; the table below lists every value`}
              >
                {RINGS.map(p => (
                  <polygon
                    key={p}
                    points={profile.axes
                      .map((_, i) => point(i, profile.axes.length, (SIZE.r * p) / 100).join(','))
                      .join(' ')}
                    fill="none"
                    className="stroke-[var(--color-border-light)] dark:stroke-[var(--color-border)]"
                  />
                ))}
                {profile.axes.map((ax, i) => {
                  const [x, y] = point(i, profile.axes.length, SIZE.r)
                  return (
                    <line
                      key={ax.key}
                      x1={SIZE.cx}
                      y1={SIZE.cy}
                      x2={x}
                      y2={y}
                      className="stroke-[var(--color-border-light)] dark:stroke-[var(--color-border)]"
                    />
                  )
                })}
                {(['a', 'b'] as const).map(side => {
                  const key = side === 'a' ? 'pct_a' : 'pct_b'
                  const pts = polygon(profile.axes, key)
                  if (!pts) return null
                  const color = side === 'a' ? 'var(--color-fighter-a)' : 'var(--color-fighter-b)'
                  return (
                    <g key={side}>
                      <polygon
                        points={pts}
                        fill={color}
                        fillOpacity={side === 'a' ? 0.18 : 0.14}
                        stroke={color}
                        strokeWidth={2}
                        strokeLinejoin="round"
                      />
                      {profile.axes.map((ax, i) => {
                        const pct = ax[key]
                        if (pct == null) return null
                        const [x, y] = point(i, profile.axes.length, (SIZE.r * pct) / 100)
                        const value = side === 'a' ? ax.value_a : ax.value_b
                        return (
                          <circle
                            key={ax.key}
                            cx={x}
                            cy={y}
                            r={4}
                            fill={color}
                            className="stroke-[var(--color-surface-light)] dark:stroke-[var(--color-surface)]"
                            strokeWidth={2}
                          >
                            <title>{`${ax.label}: ${side === 'a' ? lastA : lastB} ${value} (${ordinal(pct)} percentile)`}</title>
                          </circle>
                        )
                      })}
                    </g>
                  )
                })}
                {profile.axes.map((ax, i) => (
                  <AxisLabel key={ax.key} i={i} n={profile.axes.length} text={ax.label} />
                ))}
              </svg>

              <table className="w-full border-collapse text-xs">
                <thead>
                  <tr className="text-left text-[var(--color-text-muted)]">
                    <th className="py-1 font-medium">
                      <span className="sr-only">Category</span>
                    </th>
                    <th className="whitespace-nowrap py-1 pl-3 text-right font-medium">{lastA}</th>
                    <th className="whitespace-nowrap py-1 pl-3 text-right font-medium">{lastB}</th>
                  </tr>
                </thead>
                <tbody>
                  {profile.axes.map(ax => (
                    <tr
                      key={ax.key}
                      className="border-t border-[var(--color-border-light)] dark:border-[var(--color-border)]"
                    >
                      <td className="py-1.5 pr-2 align-top text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
                        {ax.label}
                        <span className="block text-xs text-[var(--color-text-muted)]">
                          {ax.unit}
                        </span>
                      </td>
                      <td className="py-1.5 pl-3 text-right align-top font-mono tabular-nums text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
                        {cell(ax.value_a, ax.pct_a)}
                      </td>
                      <td className="py-1.5 pl-3 text-right align-top font-mono tabular-nums text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]">
                        {cell(ax.value_b, ax.pct_b)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </>
      )}
    </section>
  )
}
