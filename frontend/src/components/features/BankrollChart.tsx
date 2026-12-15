import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { money, type Bet } from '@utils/betting'

interface Props {
  bets: Bet[]
  start: number
  /** Changes when the line should draw itself again (a new strategy or date range). */
  drawKey: number
  /** The 90% confidence interval, [low, high], one value per bet plus the start. */
  band?: [number[], number[]]
}

const md = (d: string) =>
  new Date(d + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
const DRAW_MS = 2500
const STEPS = [50, 100, 250, 500, 1000, 2500, 5000, 10000]

/**
 * The bankroll after each bet, against betting the Vegas favorite on the same
 * fights. The dashed line is where it started. The line is green above the
 * start and red below it. The shaded band is where 90% of bankrolls land when
 * each bet wins only as often as its odds say.
 */
export default function BankrollChart({ bets, start, drawKey, band }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const reveal = useRef<SVGRectElement>(null)
  const clipId = 'bankroll-' + useId().replace(/[^a-zA-Z0-9]/g, '') // a plain id, safe inside url(#...)
  const [size, setSize] = useState({ w: 0, h: 0 })

  useEffect(() => {
    const el = box.current
    if (!el) return
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // Draw the line from left to right by widening a clip window over it, unless
  // the viewer prefers less motion. A clip needs no path length: the earlier
  // stroke-dash version used getTotalLength(), which Safari on iPhone under-
  // reports for the long "All" line, so its dash pattern repeated and the line
  // appeared at the start, middle and end at once (2026-12-01).
  // Layout effect: the window closes before the browser paints, so the whole
  // line never flashes for a frame before it draws.
  useLayoutEffect(() => {
    const r = reveal.current
    if (!r || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const full = () => String(box.current?.clientWidth ?? 0)
    r.setAttribute('width', '0')
    const t0 = performance.now()
    let frame = 0
    const step = (now: number) => {
      // A frame stamped just before t0 would give a negative width; clamp to 0-1.
      const k = Math.min(1, Math.max(0, (now - t0) / DRAW_MS))
      r.setAttribute('width', String(k * Number(full())))
      if (k < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => {
      cancelAnimationFrame(frame)
      r.setAttribute('width', full())
    }
    // Only a new drawKey replays it; resizing redraws without animating.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [drawKey, size.w > 0])

  const { w: W, h: H } = size
  const L = 54,
    R = 12,
    T = 10,
    B = 24

  let chart = null
  if (bets.length && W > 0) {
    const me = [start],
      fv = [start]
    for (const b of bets) {
      me.push(me.at(-1)! + b.pl)
      fv.push(fv.at(-1)! + b.fav)
    }
    const [bandLo, bandHi] = band && band[0].length === me.length ? band : [[], []]
    let lo = Math.min(...me, ...fv, ...bandLo),
      hi = Math.max(...me, ...fv, ...bandHi)
    const pad = Math.max(50, (hi - lo) * 0.08)
    lo -= pad
    hi += pad
    const x = (i: number) => L + (i / (me.length - 1)) * (W - L - R)
    const y = (v: number) => T + ((hi - v) / (hi - lo)) * (H - T - B)
    const path = (a: number[]) =>
      a.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('')
    const step = STEPS.find(s => (hi - lo) / s <= 5) ?? 20000
    const ticks: number[] = []
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v)
    const end = me.at(-1)!
    const area = bandHi.length
      ? path(bandHi) +
        bandLo
          .map((v, i) => `L${x(i).toFixed(1)} ${y(v).toFixed(1)}`)
          .reverse()
          .join('') +
        'Z'
      : ''
    const col = end >= start ? 'var(--bk-up)' : 'var(--bk-down)'
    chart = (
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="absolute inset-0 h-full w-full"
        role="img"
        aria-label={`Bankroll over ${bets.length} bets, ending at ${money(end)}`}
      >
        {area && <path d={area} fill="var(--color-text-muted)" fillOpacity={0.18} />}
        {ticks.map(v => (
          <g key={v}>
            <line
              x1={L}
              x2={W - R}
              y1={y(v)}
              y2={y(v)}
              stroke={v === start ? 'var(--color-text-muted)' : 'var(--bk-grid)'}
              strokeDasharray={v === start ? '4 4' : undefined}
            />
            <text
              x={L - 8}
              y={y(v) + 4}
              textAnchor="end"
              fontSize={11}
              className="fill-[var(--color-text-secondary-light)] dark:fill-[var(--color-text-secondary)] font-mono"
            >
              {money(v)}
            </text>
          </g>
        ))}
        <path d={path(fv)} fill="none" stroke="var(--color-text-muted)" strokeWidth={1.5} />
        <clipPath id={clipId}>
          <rect ref={reveal} x={0} y={0} width={W} height={H} />
        </clipPath>
        <g clipPath={`url(#${clipId})`}>
          <path d={path(me)} fill="none" stroke={col} strokeWidth={2.5} strokeLinejoin="round" />
          <circle cx={x(me.length - 1)} cy={y(end)} r={4} fill={col} />
        </g>
        <text
          x={L}
          y={H - 6}
          fontSize={11}
          className="fill-[var(--color-text-secondary-light)] dark:fill-[var(--color-text-secondary)]"
        >
          {md(bets[0].f.event_date)}
        </text>
        <text
          x={W - R}
          y={H - 6}
          fontSize={11}
          textAnchor="end"
          className="fill-[var(--color-text-secondary-light)] dark:fill-[var(--color-text-secondary)]"
        >
          {md(bets.at(-1)!.f.event_date)}
        </text>
      </svg>
    )
  }

  return (
    <div
      ref={box}
      className="relative mt-3 h-[clamp(220px,30vw,290px)] [--bk-up:var(--color-success-light)] [--bk-down:var(--color-error-light)] [--bk-grid:var(--color-border-light)] dark:[--bk-up:var(--color-success)] dark:[--bk-down:var(--color-error)] dark:[--bk-grid:var(--color-border)]"
    >
      {bets.length ? (
        chart
      ) : (
        <p className="py-8 text-center text-sm text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
          No fights match this slip in this time range.
        </p>
      )}
    </div>
  )
}
