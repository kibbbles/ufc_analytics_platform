import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { analyticsService } from '@services/analyticsService'
import type { BettingPick } from '@t/api'
import { useBettingAnalytics } from '@hooks/useBettingAnalytics'
import { useCalculator } from '@hooks/useCalculator'
import { presetById, rankPresets } from '@utils/betting'
import { UPCOMING_PRESETS } from '@utils/strategyLens'
import { StrategyLensContext, type StrategyChoice, type StrategyLensValue } from './strategyLensContextValue'

// The settled picks change once a week, so one fetch serves the whole visit.
let picksRequest: Promise<BettingPick[]> | null = null
function loadPicks(): Promise<BettingPick[]> {
  picksRequest ??= analyticsService.getBettingPicks().then(
    (r) => r.picks,
    (err) => {
      picksRequest = null
      throw err
    },
  )
  return picksRequest
}

/**
 * Betting Analytics for the Upcoming page: the switch, the strategy chosen in
 * the picker (kept in the URL as ?strategy=, absent for All strategies), and
 * the ranking from Betting Insights, fetched only once the switch is on.
 */
export function StrategyLensProvider({ children }: { children: ReactNode }) {
  const [on, setOn] = useBettingAnalytics()
  const { setOpen: setCalculatorOpen } = useCalculator()
  const [params, setParams] = useSearchParams()
  const preset = useMemo(() => {
    const p = presetById(params.get('strategy'))
    return p && UPCOMING_PRESETS.includes(p) ? p : null
  }, [params])
  const choice: StrategyChoice = preset?.id ?? 'all'

  const setChoice = useCallback(
    (c: StrategyChoice) =>
      setParams(
        (p) => {
          const n = new URLSearchParams(p)
          if (c === 'all') n.delete('strategy')
          else n.set('strategy', c)
          return n
        },
        { replace: true },
      ),
    [setParams],
  )

  const switchTo = useCallback(
    (next: boolean) => {
      setOn(next)
      // Off hides the calculator too, so close it rather than leave it open behind a hidden button.
      if (!next) setCalculatorOpen(false)
    },
    [setOn, setCalculatorOpen],
  )

  const [picks, setPicks] = useState<BettingPick[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (!on || picks) return
    let cancelled = false
    loadPicks().then(
      (p) => { if (!cancelled) { setPicks(p); setFailed(false) } },
      () => { if (!cancelled) setFailed(true) },
    )
    return () => { cancelled = true }
  }, [on, picks, attempt])

  const ranked = useMemo(() => (picks ? rankPresets(picks) : []), [picks])
  const options = useMemo(() => {
    const rank = new Map(ranked.map((r) => [r.id, r.rank]))
    return [...UPCOMING_PRESETS].sort((a, b) => (rank.get(a.id) ?? 99) - (rank.get(b.id) ?? 99))
  }, [ranked])

  const value: StrategyLensValue = {
    on,
    setOn: switchTo,
    choice,
    setChoice,
    preset,
    status: !on ? 'off' : picks ? 'ready' : failed ? 'error' : 'loading',
    retry: () => { setFailed(false); setAttempt((a) => a + 1) },
    picks: picks ?? [],
    ranked,
    options,
  }
  return <StrategyLensContext.Provider value={value}>{children}</StrategyLensContext.Provider>
}
