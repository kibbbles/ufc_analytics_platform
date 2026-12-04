import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { getStoredItem, setStoredItem, STORAGE_KEYS } from '@utils/localStorage'
import { CalculatorContext, type CalcBout, type CalcEntry } from './calculatorContextValue'

/** Bouts whose typed odds are kept; the oldest edit is dropped past this. */
const MAX_ENTRIES = 100

interface Stored {
  stake: string
  entries: Record<string, CalcEntry>
  /** The bout last priced, so the Upcoming page's dropdown reopens on it. */
  last?: string
}

const line = (odds: number | null) => (odds == null ? '' : String(odds))

/**
 * One EV calculator for the upcoming pages. What a visitor types is kept per bout,
 * so opening a bout from the card list and then its own page shows the same numbers,
 * and it survives a reload. A bout nobody has typed into shows the current line.
 */
export function CalculatorProvider({ children }: { children: ReactNode }) {
  const [stored, setStored] = useState<Stored>(() => {
    const s = getStoredItem<Partial<Stored>>(STORAGE_KEYS.CALCULATOR)
    return { stake: s?.stake ?? '100', entries: s?.entries ?? {}, last: s?.last }
  })
  const [bout, setBout] = useState<CalcBout | null>(null)
  const [open, setOpen] = useState(false)

  useEffect(() => setStoredItem(STORAGE_KEYS.CALCULATOR, stored), [stored])

  const show = useCallback((b: CalcBout, openIt?: boolean) => {
    setBout(b)
    setStored(s => (s.last === b.fightId ? s : { ...s, last: b.fightId }))
    if (openIt) setOpen(true)
  }, [])

  const setStake = useCallback((stake: string) => setStored(s => ({ ...s, stake })), [])

  const setOdds = useCallback(
    (b: CalcBout, side: 'a' | 'b', value: string) =>
      setStored(s => {
        const prev = s.entries[b.fightId] ?? { a: line(b.oddsA), b: line(b.oddsB) }
        // Re-insert so the most recently edited bouts are the ones kept.
        const rest = { ...s.entries }
        delete rest[b.fightId]
        const ids = Object.keys(rest)
        for (const id of ids.slice(0, Math.max(0, ids.length - MAX_ENTRIES + 1))) delete rest[id]
        return { ...s, entries: { ...rest, [b.fightId]: { ...prev, [side]: value } } }
      }),
    [],
  )

  const entryFor = useCallback((fightId: string) => stored.entries[fightId], [stored.entries])

  const value = useMemo(
    () => ({
      bout,
      open,
      stake: stored.stake,
      lastFightId: stored.last ?? null,
      entryFor,
      show,
      setOpen,
      setStake,
      setOdds,
    }),
    [bout, open, stored.stake, stored.last, entryFor, show, setStake, setOdds],
  )
  return <CalculatorContext.Provider value={value}>{children}</CalculatorContext.Provider>
}
