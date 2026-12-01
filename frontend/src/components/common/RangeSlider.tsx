import type { CSSProperties } from 'react'

interface Props {
  min: number
  max: number
  step: number
  value: [number, number]
  onChange: (value: [number, number]) => void
  /** Names the two handles for screen readers: "<label>, low end" and "<label>, high end". */
  label: string
  /**
   * One handle, for a minimum: the high end stays at max and only the low
   * handle shows, named "<label>" alone.
   */
  minOnly?: boolean
}

const THUMB =
  '[&::-webkit-slider-thumb]:pointer-events-auto [&::-webkit-slider-thumb]:appearance-none ' +
  '[&::-webkit-slider-thumb]:h-[22px] [&::-webkit-slider-thumb]:w-[22px] [&::-webkit-slider-thumb]:rounded-full ' +
  '[&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-[var(--color-primary)] [&::-webkit-slider-thumb]:bg-white ' +
  '[&::-webkit-slider-thumb]:mt-[7px] [&::-webkit-slider-thumb]:cursor-grab ' +
  '[&::-webkit-slider-runnable-track]:h-9 [&::-webkit-slider-runnable-track]:bg-transparent ' +
  '[&::-moz-range-thumb]:pointer-events-auto [&::-moz-range-thumb]:h-[18px] [&::-moz-range-thumb]:w-[18px] ' +
  '[&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-2 [&::-moz-range-thumb]:border-[var(--color-primary)] ' +
  '[&::-moz-range-thumb]:bg-white [&::-moz-range-thumb]:cursor-grab ' +
  'focus-visible:outline-none focus-visible:[&::-webkit-slider-thumb]:ring-4 focus-visible:[&::-webkit-slider-thumb]:ring-[var(--color-primary)]/40 ' +
  '[&::-moz-range-track]:bg-transparent'

/**
 * A two-handle range: two native range inputs over one rail, so keyboard,
 * touch and screen readers work as they do on any slider. The handles cannot
 * cross: a handle dragged past the other stops where the other one is.
 */
export default function RangeSlider({ min, max, step, value: [lo, hi], onChange, label, minOnly = false }: Props) {
  const at = (v: number) => (v - min) / (max - min)
  const fill: CSSProperties = {
    left: `calc(10px + (100% - 20px) * ${at(lo)})`,
    width: `calc((100% - 20px) * ${at(hi) - at(lo)})`,
  }
  const input = (which: 'lo' | 'hi') => (
    <input
      type="range"
      min={min}
      max={max}
      step={step}
      value={which === 'lo' ? lo : hi}
      aria-label={minOnly ? label : `${label}, ${which === 'lo' ? 'low' : 'high'} end`}
      onChange={(e) => {
        const v = Number(e.target.value)
        onChange(which === 'lo' ? [Math.min(v, hi), hi] : [lo, Math.max(v, lo)])
      }}
      className={`pointer-events-none absolute inset-0 m-0 h-9 w-full appearance-none bg-transparent ${THUMB}`}
    />
  )
  return (
    <div className="relative my-0.5 h-9">
      <div className="absolute left-2.5 right-2.5 top-4 h-1 rounded-sm bg-[var(--color-border-light)] dark:bg-[var(--color-border)]" />
      <div className="absolute top-4 h-1 rounded-sm bg-[var(--color-primary)]" style={fill} />
      {input('lo')}
      {!minOnly && input('hi')}
    </div>
  )
}
