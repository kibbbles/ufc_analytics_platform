import type { TooltipContentProps, TooltipValueType } from 'recharts'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import type { StyleStatsByWeightClassPoint } from '@t/api'

interface PanelProps {
  data: StyleStatsByWeightClassPoint[]
  dataKey: keyof StyleStatsByWeightClassPoint
  label: string
  formatValue: (v: number) => string
  color: string
  currentYear: number
}

function MetricPanel({ data, dataKey, label, formatValue, color, currentYear }: PanelProps) {
  return (
    <div className="flex flex-col gap-2">
      <p className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
        {label}
      </p>
      <ResponsiveContainer width="100%" height={160}>
        <LineChart data={data} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
          <CartesianGrid
            strokeDasharray="3 3"
            stroke="var(--color-border-light)"
            className="dark:[stroke:var(--color-border)]"
            vertical={false}
          />
          <XAxis
            dataKey="year"
            tick={{ fontSize: 11, fill: 'var(--color-text-muted)' }}
            tickLine={false}
            axisLine={false}
            interval="preserveStartEnd"
          />
          <YAxis
            tickFormatter={formatValue}
            tick={{ fontSize: 11, fill: 'var(--color-text-muted)' }}
            tickLine={false}
            axisLine={false}
            width={36}
            domain={['auto', 'auto']}
          />
          <Tooltip
            content={(props: TooltipContentProps<TooltipValueType, string | number>) => {
              if (!props.active || !props.payload?.length) return null
              const d = props.payload[0]?.payload as StyleStatsByWeightClassPoint
              return (
                <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-white dark:bg-[var(--color-surface)] px-3 py-2 text-xs shadow-lg">
                  <p className="font-bold">{d.year}</p>
                  <p style={{ color }}>
                    {label}: {formatValue(d[dataKey] as number)}
                  </p>
                  <p className="mt-1 text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                    {d.fight_count} fights
                  </p>
                </div>
              )
            }}
          />
          <Line
            dataKey={dataKey as string}
            stroke={color}
            strokeWidth={2}
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            dot={(props: any) => {
              if (props.payload?.year === currentYear) {
                return (
                  <circle
                    key={props.index}
                    cx={props.cx}
                    cy={props.cy}
                    r={3}
                    fill="none"
                    stroke={color}
                    strokeWidth={2}
                  />
                )
              }
              return <g key={props.index} />
            }}
            connectNulls
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

interface Props {
  data: StyleStatsByWeightClassPoint[]
  weightClass: string
}

export default function FighterStatsTimeSeriesChart({ data, weightClass }: Props) {
  const currentYear = new Date().getFullYear()

  const filtered = data.filter(d => d.weight_class === weightClass).sort((a, b) => a.year - b.year)

  if (!filtered.length) {
    return (
      <p className="text-sm text-[var(--color-text-muted)]">
        No output stats for {weightClass} fights since 2015.
      </p>
    )
  }

  const panels: Omit<PanelProps, 'data' | 'currentYear'>[] = [
    {
      dataKey: 'avg_slpm',
      label: 'Sig. Strikes/min',
      formatValue: v => v.toFixed(1),
      color: 'var(--color-chart-1)',
    },
    {
      dataKey: 'avg_sapm',
      label: 'Strikes Absorbed/min',
      formatValue: v => v.toFixed(1),
      color: 'var(--color-chart-1)',
    },
    {
      dataKey: 'avg_str_acc',
      label: 'Striking Accuracy',
      formatValue: v => `${(v * 100).toFixed(0)}%`,
      color: 'var(--color-chart-1)',
    },
    {
      dataKey: 'avg_str_def',
      label: 'Strike Defense',
      formatValue: v => `${(v * 100).toFixed(0)}%`,
      color: 'var(--color-chart-1)',
    },
    {
      dataKey: 'avg_td_per_fight',
      label: 'Takedowns/fight',
      formatValue: v => v.toFixed(1),
      color: 'var(--color-chart-2)',
    },
    {
      dataKey: 'avg_td_acc',
      label: 'Takedown Accuracy',
      formatValue: v => `${(v * 100).toFixed(0)}%`,
      color: 'var(--color-chart-2)',
    },
    {
      dataKey: 'avg_td_def',
      label: 'Takedown Defense',
      formatValue: v => `${(v * 100).toFixed(0)}%`,
      color: 'var(--color-chart-2)',
    },
    {
      dataKey: 'avg_sub_per_fight',
      label: 'Sub. Attempts/fight',
      formatValue: v => v.toFixed(2),
      color: 'var(--color-chart-2)',
    },
    {
      dataKey: 'avg_ctrl_seconds',
      label: 'Control time (s)',
      formatValue: v => `${Math.round(v)}s`,
      color: 'var(--color-chart-3)',
    },
  ]

  const hasPartialYear = filtered.some(d => d.year === currentYear)
  const latestYear = filtered[filtered.length - 1]?.year ?? currentYear
  const missingYears = latestYear < currentYear - 1

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-6">
        {panels.map(p => (
          <MetricPanel key={String(p.dataKey)} data={filtered} {...p} currentYear={currentYear} />
        ))}
      </div>
      {hasPartialYear && (
        <p className="text-xs text-[var(--color-text-muted)]">
          ○ Open circle = {currentYear} (partial year, fights still ongoing).
        </p>
      )}
      {missingYears && (
        <p className="text-xs text-[var(--color-text-muted)]">
          Data runs through {latestYear}. Later years had fewer than 5 fights with complete stats
          recorded.
        </p>
      )}
    </div>
  )
}
