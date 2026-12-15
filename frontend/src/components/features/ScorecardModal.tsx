import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { pastPredictionsService } from '@services/pastPredictionsService'
import { LoadingSkeleton } from '@components/common'
import { formatDate } from '@utils/format'
import { sideSurname } from '@utils/fightSides'
import { calibrationVerdict } from '@utils/calibration'
import type {
  PastPredictionModalStats,
  PastPredictionItem,
  VegasComparison,
  VegasBucketStat,
  CalibrationBin,
} from '@t/api'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function formatPct(v: number): string {
  return (v * 100).toFixed(1) + '%'
}

/** One-sentence reading of the live calibration table, computed from its bins. */
function calibrationSummary(bins: CalibrationBin[]): string {
  const describe = (b: CalibrationBin) =>
    `${b.label} (says ${formatPct(b.predicted)}, wins ${formatPct(b.actual)})`
  const over = bins.filter(b => calibrationVerdict(b.predicted, b.actual, b.fights) === 'over')
  const under = bins.filter(b => calibrationVerdict(b.predicted, b.actual, b.fights) === 'under')
  const parts: string[] = []
  if (over.length) parts.push(`overconfident in ${over.map(describe).join(' and ')}`)
  if (under.length) parts.push(`underconfident in ${under.map(describe).join(' and ')}`)
  const verdict = parts.length
    ? `On this record the model is ${parts.join(', and ')}.`
    : 'On this record every bin is within sampling noise of the probability it shows.'
  const total = bins.reduce((n, b) => n + b.fights, 0)
  const above80 = bins.filter(b => b.predicted >= 0.8).reduce((n, b) => n + b.fights, 0)
  return total > 0
    ? `${verdict} ${formatPct(above80 / total)} of live picks are above 80%.`
    : verdict
}

/** Surname of the fighter the model picked. */
function pickSurname(item: PastPredictionItem): string {
  const id = item.predicted_winner_id
  const side = !id ? null : id === item.fighter_a_id ? 'a' : id === item.fighter_b_id ? 'b' : null
  return (side && sideSurname(item, side)) || '—'
}

// ---------------------------------------------------------------------------
// Fight row (compact, used inside the modal list)
// ---------------------------------------------------------------------------

function ModalFightRow({ item }: { item: PastPredictionItem }) {
  const isUpset = item.is_upset
  const isCorrect = item.is_correct

  const hasPrediction = item.predicted_winner_id != null

  let indicator: string
  let indicatorColor: string
  if (!hasPrediction) {
    indicator = '·'
    indicatorColor = 'text-[var(--color-text-muted)]'
  } else if (isUpset) {
    indicator = '~'
    indicatorColor = 'text-[var(--color-warning-light)] dark:text-[var(--color-warning)]'
  } else if (isCorrect) {
    indicator = '✓'
    indicatorColor = 'text-[var(--color-success-light)] dark:text-[var(--color-success)]'
  } else {
    indicator = '✗'
    indicatorColor = 'text-[var(--color-error-light)] dark:text-[var(--color-error)]'
  }

  const rowBg = isUpset ? 'bg-[var(--color-warning)]/5' : ''

  return (
    <Link
      to={`/past-predictions/fights/${item.fight_id}`}
      className={`flex items-center gap-2 py-2.5 border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] last:border-0 ${rowBg}`}
    >
      <span className={`font-mono font-bold text-sm w-4 shrink-0 ${indicatorColor}`}>
        {indicator}
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-xs font-medium leading-tight truncate">
          {item.fighter_a_name ?? '?'} vs {item.fighter_b_name ?? '?'}
        </p>
        <p className="text-xs text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)] truncate">
          {item.event_name ?? '—'}
          {item.event_date ? ` · ${formatDate(item.event_date)}` : ''}
        </p>
      </div>
      <div className="shrink-0 text-right">
        {item.confidence != null && (
          <p className="font-mono text-xs tabular-nums text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
            {formatPct(item.confidence)}
          </p>
        )}
        <p className="text-xs text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
          {pickSurname(item)}
        </p>
      </div>
    </Link>
  )
}

// ---------------------------------------------------------------------------
// Props
// ---------------------------------------------------------------------------

export type ScorecardModalMode = 'backtest' | 'pre_fight'

interface Props {
  mode: ScorecardModalMode
  onClose: () => void
}

// ---------------------------------------------------------------------------
// Modal
// ---------------------------------------------------------------------------

export default function ScorecardModal({ mode, onClose }: Props) {
  const [stats, setStats] = useState<PastPredictionModalStats | null>(null)
  const [fights, setFights] = useState<PastPredictionItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const title = mode === 'backtest' ? 'Backtested (Corrected Model)' : 'Live Track Record'

  // Keyboard + scroll lock
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
    }
  }, [onClose])

  // Fetch on open
  useEffect(() => {
    let cancelled = false
    const source = mode === 'pre_fight' ? 'pre_fight_archive' : 'backfill'

    Promise.all([
      pastPredictionsService.getModalStats(),
      pastPredictionsService.searchFights({
        prediction_source: source,
        page: 1,
        page_size: 20,
      }),
    ])
      .then(([statsData, fightsData]) => {
        if (!cancelled) {
          setStats(statsData)
          setFights(fightsData.data)
          setLoading(false)
        }
      })
      .catch(err => {
        if (!cancelled) {
          setError(err?.message ?? 'Failed to load')
          setLoading(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [mode])

  const section = stats ? (mode === 'backtest' ? stats.backtest : stats.pre_fight) : null

  return (
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 z-40 bg-black/60 p-4 flex items-center justify-center"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Centered modal */}
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`${title} details`}
        className="fixed inset-0 z-50 flex items-center justify-center p-4 pointer-events-none"
      >
        <div className="pointer-events-auto w-full max-w-lg flex flex-col rounded-xl border border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-white dark:bg-[var(--color-surface)] shadow-2xl max-h-[85vh]">
          {/* Header */}
          <div className="flex items-center justify-between px-5 py-4 shrink-0 border-b border-[var(--color-border-light)] dark:border-[var(--color-border)]">
            <h2 className="type-section-title">{title}</h2>
            <button
              onClick={onClose}
              className="rounded-md p-1 text-[var(--color-text-muted)] hover:text-[var(--color-text-primary-light)] dark:hover:text-[var(--color-text-primary)]"
              aria-label="Close"
            >
              <svg
                className="h-5 w-5"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2}
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>

          {/* Scrollable content */}
          <div className="overflow-y-auto flex-1 px-5 py-4 space-y-5 pb-6">
            {loading ? (
              <LoadingSkeleton lines={8} />
            ) : error ? (
              <p className="text-sm text-[var(--color-error-light)] dark:text-[var(--color-error)] text-center py-4">
                {error}
              </p>
            ) : (
              <>
                {/* Model performance — Brier + ROC-AUC */}
                {section && (section.brier_score != null || section.roc_auc != null) && (
                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] px-3 py-2.5">
                      <p className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                        Brier Score
                      </p>
                      <p className="font-mono text-lg font-bold tabular-nums mt-0.5">
                        {section.brier_score != null ? section.brier_score.toFixed(3) : '—'}
                      </p>
                      <p className="text-xs text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)] mt-0.5">
                        {section.brier_skill_score != null
                          ? `${(section.brier_skill_score * 100).toFixed(1)}% better than random`
                          : 'lower is better · 0.25 = random'}
                      </p>
                    </div>
                    <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] px-3 py-2.5">
                      <p className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                        ROC-AUC
                      </p>
                      <p className="font-mono text-lg font-bold tabular-nums mt-0.5">
                        {section.roc_auc != null ? section.roc_auc.toFixed(3) : '—'}
                      </p>
                      <p className="text-xs text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)] mt-0.5">
                        higher is better · 0.5 = random
                      </p>
                    </div>
                  </div>
                )}

                {/* Calibration callout */}
                {section &&
                  (section.avg_conf_correct != null || section.avg_conf_incorrect != null) && (
                    <div className="grid grid-cols-2 gap-3">
                      <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] px-3 py-2.5">
                        <p className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                          Avg conviction · correct
                        </p>
                        <p className="font-mono text-lg font-bold tabular-nums text-[var(--color-success-light)] dark:text-[var(--color-success)] mt-0.5">
                          {section.avg_conf_correct != null
                            ? formatPct(section.avg_conf_correct)
                            : '—'}
                        </p>
                      </div>
                      <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] px-3 py-2.5">
                        <p className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                          Avg conviction · wrong
                        </p>
                        <p className="font-mono text-lg font-bold tabular-nums text-[var(--color-error-light)] dark:text-[var(--color-error)] mt-0.5">
                          {section.avg_conf_incorrect != null
                            ? formatPct(section.avg_conf_incorrect)
                            : '—'}
                        </p>
                      </div>
                    </div>
                  )}

                {/* Confidence buckets */}
                {section && section.conf_buckets.length > 0 && (
                  <div>
                    <h3 className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)] mb-2">
                      By Conviction
                    </h3>
                    <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] overflow-hidden">
                      <table className="w-full text-xs">
                        <thead>
                          <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-[var(--color-border)]/10">
                            <th className="text-left px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                              Range
                            </th>
                            <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                              Fights
                            </th>
                            <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                              Correct
                            </th>
                            <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                              Accuracy
                            </th>
                          </tr>
                        </thead>
                        <tbody>
                          {section.conf_buckets.map(b => (
                            <tr
                              key={b.label}
                              className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] last:border-0"
                            >
                              <td className="px-3 py-2 font-mono tabular-nums">{b.label}</td>
                              <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                {b.fights}
                              </td>
                              <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                {b.correct}
                              </td>
                              <td className="px-3 py-2 font-mono tabular-nums text-right font-semibold">
                                {formatPct(b.accuracy)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {/* Weight class breakdown */}
                {section && section.weight_classes.length > 0 && (
                  <div>
                    <h3 className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)] mb-2">
                      By weight class
                    </h3>
                    <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] overflow-hidden">
                      <table className="w-full text-xs">
                        <thead>
                          <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-[var(--color-border)]/10">
                            <th className="text-left px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                              Class
                            </th>
                            <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                              Fights
                            </th>
                            <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                              Accuracy
                            </th>
                          </tr>
                        </thead>
                        <tbody>
                          {section.weight_classes.map(w => (
                            <tr
                              key={w.weight_class}
                              className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] last:border-0"
                            >
                              <td className="px-3 py-2 truncate max-w-[140px]">{w.weight_class}</td>
                              <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                {w.fights}
                              </td>
                              <td className="px-3 py-2 font-mono tabular-nums text-right font-semibold">
                                {formatPct(w.accuracy)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {/* vs-Vegas comparison — pre-fight modal, pre_fight_archive only (fully no look-ahead) */}
                {mode === 'pre_fight' &&
                  stats?.vegas_pre_fight &&
                  stats.vegas_pre_fight.sample_size > 0 &&
                  (() => {
                    const v = stats.vegas_pre_fight as VegasComparison
                    return (
                      <div className="space-y-3">
                        <h3 className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                          Model vs Vegas ({v.sample_size} fights)
                        </h3>
                        <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] overflow-hidden">
                          <table className="w-full text-xs">
                            <thead>
                              <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-[var(--color-border)]/10">
                                <th className="text-left px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                  {' '}
                                </th>
                                <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                  Record
                                </th>
                                <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                  Accuracy
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)]">
                                <td className="px-3 py-2">Model</td>
                                <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                  {Math.round(v.model_accuracy * v.sample_size)}/{v.sample_size}
                                </td>
                                <td className="px-3 py-2 font-mono tabular-nums text-right font-semibold">
                                  {formatPct(v.model_accuracy)}
                                </td>
                              </tr>
                              <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)]">
                                <td className="px-3 py-2">Vegas</td>
                                <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                  {Math.round(v.vegas_accuracy * v.sample_size)}/{v.sample_size}
                                </td>
                                <td className="px-3 py-2 font-mono tabular-nums text-right font-semibold">
                                  {formatPct(v.vegas_accuracy)}
                                </td>
                              </tr>
                              {v.disagree_count > 0 && v.disagree_accuracy != null && (
                                <tr>
                                  <td className="px-3 py-2 text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    Model when disagreeing
                                  </td>
                                  <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    {Math.round(v.disagree_accuracy * v.disagree_count)}/
                                    {v.disagree_count}
                                  </td>
                                  <td className="px-3 py-2 font-mono tabular-nums text-right font-semibold">
                                    {formatPct(v.disagree_accuracy)}
                                  </td>
                                </tr>
                              )}
                            </tbody>
                          </table>
                        </div>
                        {v.by_conviction.length > 0 && v.disagree_count > 0 && (
                          <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] overflow-hidden">
                            <table className="w-full text-xs">
                              <thead>
                                <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-[var(--color-border)]/10">
                                  <th className="text-left px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    Conviction
                                  </th>
                                  <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    Model
                                  </th>
                                  <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    Vegas
                                  </th>
                                  <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    Disagree
                                  </th>
                                </tr>
                              </thead>
                              <tbody>
                                {v.by_conviction.map((b: VegasBucketStat) => (
                                  <tr
                                    key={b.label}
                                    className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] last:border-0"
                                  >
                                    <td className="px-3 py-2 font-mono tabular-nums">{b.label}</td>
                                    <td className="px-3 py-2 font-mono tabular-nums text-right">
                                      {formatPct(b.model_accuracy)}
                                    </td>
                                    <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                      {formatPct(b.vegas_accuracy)}
                                    </td>
                                    <td className="px-3 py-2 font-mono tabular-nums text-right">
                                      {b.disagree_count === 0 || b.disagree_accuracy == null ? (
                                        <span className="text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                          —
                                        </span>
                                      ) : (
                                        <span
                                          className={
                                            b.disagree_accuracy >= b.vegas_accuracy
                                              ? 'text-[var(--color-success-light)] dark:text-[var(--color-success)]'
                                              : 'text-[var(--color-primary)]'
                                          }
                                        >
                                          {formatPct(b.disagree_accuracy)}{' '}
                                          <span className="text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                            ({b.disagree_count})
                                          </span>
                                        </span>
                                      )}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>
                    )
                  })()}

                {/* vs-Vegas comparison — backtested modal (backfill only), when sample > 0 */}
                {mode === 'backtest' &&
                  stats?.vegas_backtest &&
                  stats.vegas_backtest.sample_size > 0 &&
                  (() => {
                    const v = stats.vegas_backtest as VegasComparison
                    return (
                      <div className="space-y-3">
                        <h3 className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                          Model vs Vegas ({v.sample_size} fights)
                        </h3>

                        {/* Overall summary */}
                        <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] overflow-hidden">
                          <table className="w-full text-xs">
                            <thead>
                              <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-[var(--color-border)]/10">
                                <th className="text-left px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                  {' '}
                                </th>
                                <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                  Record
                                </th>
                                <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                  Accuracy
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)]">
                                <td className="px-3 py-2">Model</td>
                                <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                  {Math.round(v.model_accuracy * v.sample_size)}/{v.sample_size}
                                </td>
                                <td className="px-3 py-2 font-mono tabular-nums text-right font-semibold">
                                  {formatPct(v.model_accuracy)}
                                </td>
                              </tr>
                              <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)]">
                                <td className="px-3 py-2">Vegas</td>
                                <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                  {Math.round(v.vegas_accuracy * v.sample_size)}/{v.sample_size}
                                </td>
                                <td className="px-3 py-2 font-mono tabular-nums text-right font-semibold">
                                  {formatPct(v.vegas_accuracy)}
                                </td>
                              </tr>
                              {v.disagree_count > 0 && v.disagree_accuracy != null && (
                                <tr>
                                  <td className="px-3 py-2 text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    Model when disagreeing
                                  </td>
                                  <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    {Math.round(v.disagree_accuracy * v.disagree_count)}/
                                    {v.disagree_count}
                                  </td>
                                  <td className="px-3 py-2 font-mono tabular-nums text-right font-semibold">
                                    {formatPct(v.disagree_accuracy)}
                                  </td>
                                </tr>
                              )}
                            </tbody>
                          </table>
                        </div>

                        {/* Per-conviction breakdown — only when there's at least one disagreement */}
                        {v.by_conviction.length > 0 && v.disagree_count > 0 && (
                          <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] overflow-hidden">
                            <table className="w-full text-xs">
                              <thead>
                                <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-[var(--color-border)]/10">
                                  <th className="text-left px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    Conviction
                                  </th>
                                  <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    Model
                                  </th>
                                  <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    Vegas
                                  </th>
                                  <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    Disagree
                                  </th>
                                </tr>
                              </thead>
                              <tbody>
                                {v.by_conviction.map((b: VegasBucketStat) => (
                                  <tr
                                    key={b.label}
                                    className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] last:border-0"
                                  >
                                    <td className="px-3 py-2 font-mono tabular-nums">{b.label}</td>
                                    <td className="px-3 py-2 font-mono tabular-nums text-right">
                                      {formatPct(b.model_accuracy)}
                                    </td>
                                    <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                      {formatPct(b.vegas_accuracy)}
                                    </td>
                                    <td className="px-3 py-2 font-mono tabular-nums text-right">
                                      {b.disagree_count === 0 || b.disagree_accuracy == null ? (
                                        <span className="text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                          —
                                        </span>
                                      ) : (
                                        <span
                                          className={
                                            b.disagree_accuracy >= b.vegas_accuracy
                                              ? 'text-[var(--color-success-light)] dark:text-[var(--color-success)]'
                                              : 'text-[var(--color-primary)]'
                                          }
                                        >
                                          {formatPct(b.disagree_accuracy)}{' '}
                                          <span className="text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                            ({b.disagree_count})
                                          </span>
                                        </span>
                                      )}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>
                    )
                  })()}

                {/* Calibration — are the displayed live probabilities honest? */}
                {mode === 'pre_fight' &&
                  stats?.calibration_pre_fight &&
                  stats.calibration_pre_fight.length > 0 && (
                    <div className="space-y-2">
                      <h3 className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                        Calibration: is the displayed probability honest?
                      </h3>
                      <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] overflow-hidden">
                        <table className="w-full text-xs">
                          <thead>
                            <tr className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] bg-[var(--color-border)]/10">
                              <th className="text-left px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                Model said
                              </th>
                              <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                Actually won
                              </th>
                              <th className="text-right px-3 py-2 font-medium text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                Fights
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            {stats.calibration_pre_fight.map(b => {
                              const off =
                                calibrationVerdict(b.predicted, b.actual, b.fights) !== 'noise'
                              return (
                                <tr
                                  key={b.label}
                                  className="border-b border-[var(--color-border-light)] dark:border-[var(--color-border)] last:border-0"
                                >
                                  <td className="px-3 py-2 font-mono tabular-nums">
                                    {formatPct(b.predicted)}
                                  </td>
                                  <td
                                    className={`px-3 py-2 font-mono tabular-nums text-right font-semibold ${off ? 'text-[var(--color-primary)]' : ''}`}
                                  >
                                    {formatPct(b.actual)}
                                  </td>
                                  <td className="px-3 py-2 font-mono tabular-nums text-right text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                                    {b.fights}
                                  </td>
                                </tr>
                              )
                            })}
                          </tbody>
                        </table>
                      </div>
                      <p className="text-xs text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                        Each row bins live predictions by the probability shown for the model's pick
                        and reports how often that pick actually won. If the two columns diverge,
                        the displayed percentage is not honest.{' '}
                        {calibrationSummary(stats.calibration_pre_fight)}
                      </p>
                    </div>
                  )}

                {/* Recent fights */}
                {fights.length > 0 && (
                  <div>
                    <h3 className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)] mb-2">
                      Recent fights
                    </h3>
                    <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] px-3">
                      {fights.map(f => (
                        <ModalFightRow key={f.fight_id} item={f} />
                      ))}
                    </div>
                  </div>
                )}

                {fights.length === 0 && section && section.conf_buckets.length === 0 && (
                  <p className="text-center text-sm text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)] py-8">
                    No fights recorded yet.
                  </p>
                )}

                {/* No look-ahead explanation — pre_fight modal only */}
                {mode === 'pre_fight' && (
                  <div className="rounded-lg border border-[var(--color-border-light)] dark:border-[var(--color-border)] px-3 py-3 space-y-2">
                    <p className="type-label text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                      About these predictions
                    </p>
                    <p className="text-xs text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                      Live pre-fight predictions began March 14, 2026. The model scores each
                      announced bout using only fighter data available at that moment, refreshes the
                      prediction after the Sunday retrain and again on Friday and Saturday, then
                      freezes it once the fight starts. No future results, retraining runs, or
                      updated stats can change it after that.
                    </p>
                    <p className="text-xs text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                      This is the honest accuracy number: the model's real calls, never revised. The
                      "Backtested" figure instead reconstructs the current model over past fights:
                      because features are rebuilt after the fact, a 2023 fight's rolling inputs are
                      computed with hindsight already in the dataset, so it is not a live record. A
                      feature bug affecting win/loss streak inputs was corrected in July 2026; live
                      predictions frozen before then used the earlier pipeline and are kept
                      unchanged.
                    </p>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
        {/* inner card */}
      </div>
      {/* centering shell */}
    </>
  )
}
