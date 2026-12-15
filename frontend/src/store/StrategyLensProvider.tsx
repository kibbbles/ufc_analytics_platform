import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { analyticsService } from '@services/analyticsService'
import type { BettingPick } from '@t/api'
import { useBettingAnalytics } from '@hooks/useBettingAnalytics'
import { useUrlState } from '@hooks/useUrlState'
import { useCalculator } from '@hooks/useCalculator'
import { PRESETS, presetById, rankPresets } from '@utils/betting'
import {
  StrategyLensContext,
  type StrategyChoice,
  type StrategyLensValue,
} from './strategyLensContextValue'

// The settled picks change once a week, so one fetch serves the whole visit.
let picksRequest: Promise<BettingPick[]> | null = null
function loadPicks(): Promise<BettingPick[]> {
  picksRequest ??= analyticsService.getBettingPicks().then(
    r => r.picks,
    err => {
      picksRequest = null
      throw err
    },
  )
  return picksRequest
}

/** URL keys that only mean something with Betting Analytics on: the strategy, and a bout's open strategy list. */
const LENS_KEYS = { strategy: null, list: null, all: null }

/**
 * Betting Analytics for the Upcoming page: the switch, the strategy chosen in
 * the picker (kept in the URL as ?strategy=, absent for All strategies), and
 * the ranking from Betting Insights, fetched only once the switch is on.
 *
 * A link that carries a strategy or an open list shows Betting Analytics even
 * where the switch was left off, so it opens the view it was shared from;
 * the saved setting changes only when the switch is used.
 */
export function StrategyLensProvider({ children }: { children: ReactNode }) {
  const [saved, setOn] = useBettingAnalytics()
  const { setOpen: setCalculatorOpen } = useCalculator()
  const [params, patch] = useUrlState()
  const on = saved || params.has('strategy') || params.has('list')
  const preset = useMemo(() => {
    const p = presetById(params.get('strategy'))
    return p ?? null
  }, [params])
  const choice: StrategyChoice = preset?.id ?? 'all'

  // Choosing a strategy leaves the chips, so any open list closes with it.
  const setChoice = useCallback(
    (c: StrategyChoice) => patch({ strategy: c === 'all' ? null : c, list: null, all: null }),
    [patch],
  )

  const switchTo = useCallback(
    (next: boolean) => {
      setOn(next)
      if (!next) {
        // Off hides the calculator too, so close it rather than leave it open behind a hidden button.
        setCalculatorOpen(false)
        patch(LENS_KEYS)
      }
    },
    [setOn, setCalculatorOpen, patch],
  )

  const [picks, setPicks] = useState<BettingPick[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (!on || picks) return
    let cancelled = false
    loadPicks().then(
      p => {
        if (!cancelled) {
          setPicks(p)
          setFailed(false)
        }
      },
      () => {
        if (!cancelled) setFailed(true)
      },
    )
    return () => {
      cancelled = true
    }
  }, [on, picks, attempt])

  const ranked = useMemo(() => (picks ? rankPresets(picks) : []), [picks])
  const options = useMemo(() => {
    const rank = new Map(ranked.map(r => [r.id, r.rank]))
    return [...PRESETS].sort((a, b) => (rank.get(a.id) ?? 99) - (rank.get(b.id) ?? 99))
  }, [ranked])

  const value: StrategyLensValue = {
    on,
    setOn: switchTo,
    choice,
    setChoice,
    preset,
    status: !on ? 'off' : picks ? 'ready' : failed ? 'error' : 'loading',
    retry: () => {
      setFailed(false)
      setAttempt(a => a + 1)
    },
    picks: picks ?? [],
    ranked,
    options,
  }
  return <StrategyLensContext.Provider value={value}>{children}</StrategyLensContext.Provider>
}
