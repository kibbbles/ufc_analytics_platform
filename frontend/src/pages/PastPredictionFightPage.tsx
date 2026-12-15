import { useParams, Link } from 'react-router-dom'
import { useApi } from '@hooks/useApi'
import { pastPredictionsService } from '@services/pastPredictionsService'
import { fightersService } from '@services/fightersService'
import { fightsService } from '@services/fightsService'
import { BackLink, Card, LoadingSkeleton, Badge } from '@components/common'
import TaleOfTape from '@components/features/TaleOfTape'
import RecentFightMini from '@components/features/RecentFightMini'
import StyleComparison from '@components/features/fightBreakdown/StyleComparison'
import ModelReasons from '@components/features/fightBreakdown/ModelReasons'
import { formatPct as pct, formatDate } from '@utils/format'
import { resolveFightSides, orientById } from '@utils/fightSides'
import type { PastPredictionItem } from '@t/api'

export default function PastPredictionFightPage() {
  const { fight_id } = useParams<{ fight_id: string }>()

  // Base fight data — always loaded, drives the entire page
  const {
    data: fightDetail,
    loading,
    error,
  } = useApi(() => fightsService.getById(fight_id!), [fight_id])

  // Prediction — optional; 404 silently becomes null
  const { data: predItem } = useApi(
    () => pastPredictionsService.getFight(fight_id!).catch((): PastPredictionItem | null => null),
    [fight_id],
  )

  // Separate request: a slow or failed breakdown never holds up the rest of the page.
  const { data: breakdown, loading: breakdownLoading } = useApi(
    () => pastPredictionsService.getFightBreakdown(fight_id!).catch(() => null),
    [fight_id],
  )

  // Fetched in fight_details order as soon as the fight loads, then matched to
  // the page's sides by id below, never by position.
  const fdAId = fightDetail?.fighter_a_id ?? null
  const fdBId = fightDetail?.fighter_b_id ?? null

  const { data: profileFdA } = useApi(
    () => (fdAId ? fightersService.getById(fdAId) : Promise.resolve(null)),
    [fdAId],
  )
  const { data: profileFdB } = useApi(
    () => (fdBId ? fightersService.getById(fdBId) : Promise.resolve(null)),
    [fdBId],
  )
  const { data: fightsFdA } = useApi(
    () =>
      fdAId ? fightsService.getList({ fighter_id: fdAId, page_size: 5 }) : Promise.resolve(null),
    [fdAId],
  )
  const { data: fightsFdB } = useApi(
    () =>
      fdBId ? fightsService.getList({ fighter_id: fdBId, page_size: 5 }) : Promise.resolve(null),
    [fdBId],
  )

  // One order for the whole page (the prediction's, when there is one), and
  // every name looked up by fighter id. See resolveFightSides.
  const sides = fightDetail ? resolveFightSides(fightDetail, predItem) : null
  const faId = sides?.a.id ?? null
  const fbId = sides?.b.id ?? null
  const nameA = sides?.a.name ?? '—'
  const nameB = sides?.b.name ?? '—'

  const noSides = { a: null, b: null }
  const { a: fighterA, b: fighterB } = sides
    ? orientById(sides, [
        [fdAId, profileFdA],
        [fdBId, profileFdB],
      ])
    : noSides
  const { a: fightsA, b: fightsB } = sides
    ? orientById(sides, [
        [fdAId, fightsFdA],
        [fdBId, fightsFdB],
      ])
    : noSides

  // Win probability (prediction only)
  const hasPred = predItem?.win_prob_a != null && predItem?.win_prob_b != null
  const probA = predItem?.win_prob_a ?? 0
  const probB = predItem?.win_prob_b ?? 0
  const predAWins = probA >= probB

  // Actual result from base fight data, named by the winner's own id
  const winnerId = fightDetail?.winner_id
  const actualWinnerName = sides?.winner?.name ?? '—'

  const methods = [
    { label: 'KO/TKO', value: predItem?.pred_method_ko_tko },
    { label: 'Sub', value: predItem?.pred_method_sub },
    { label: 'Dec', value: predItem?.pred_method_dec },
  ]
  const topLabel = methods.reduce((a, b) => ((a.value ?? 0) > (b.value ?? 0) ? a : b)).label

  // Actual result card styling
  const isCorrect = predItem?.is_correct ?? null
  const isUpset = predItem?.is_upset ?? null
  let resultBadge: string, resultBg: string, resultBadgeCls: string
  if (isCorrect === null) {
    resultBadge = 'Result'
    resultBg = 'bg-[var(--color-border)]/20 border-[var(--color-border)]'
    resultBadgeCls = 'text-[var(--color-text-muted)]'
  } else if (isUpset) {
    resultBadge = '~ Upset'
    resultBg = 'bg-[var(--color-warning)]/10 border-[var(--color-warning)]/30'
    resultBadgeCls = 'text-[var(--color-warning-light)] dark:text-[var(--color-warning)]'
  } else if (isCorrect) {
    resultBadge = '✓ Correct'
    resultBg = 'bg-[var(--color-success)]/10 border-[var(--color-success)]/30'
    resultBadgeCls = 'text-[var(--color-success-light)] dark:text-[var(--color-success)]'
  } else {
    resultBadge = '✗ Incorrect'
    resultBg = 'bg-[var(--color-error)]/10 border-[var(--color-error)]/30'
    resultBadgeCls = 'text-[var(--color-error-light)] dark:text-[var(--color-error)]'
  }

  return (
    <div className="mx-auto max-w-[1100px]">
      {/* Reached from another page of the site it is Back; opened from a shared link, it goes to the fight's event. */}
      <BackLink
        back="any"
        to={predItem?.event_id ? `/past-predictions/events/${predItem.event_id}` : '/'}
      >
        Back
      </BackLink>

      {loading && (
        <div className="space-y-4">
          <LoadingSkeleton lines={2} />
          <LoadingSkeleton lines={4} />
          <LoadingSkeleton lines={6} />
        </div>
      )}

      {error && (
        <p className="text-sm text-[var(--color-error-light)] dark:text-[var(--color-error)]">
          {error}
        </p>
      )}

      {fightDetail && !loading && (
        <div className="space-y-4">
          {/* Header: fighter names */}
          <div className="text-center">
            <h1 className="flex flex-col items-center gap-0.5 sm:flex-row sm:flex-wrap sm:justify-center sm:gap-3">
              {faId ? (
                <Link
                  to={`/fighters/${faId}`}
                  className={`type-page-title hover:text-[var(--color-primary)] transition-colors ${
                    hasPred
                      ? predAWins
                        ? 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
                        : 'text-[var(--color-text-muted)]'
                      : winnerId === faId
                        ? 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
                        : winnerId
                          ? 'text-[var(--color-text-muted)]'
                          : ''
                  }`}
                >
                  {nameA}
                </Link>
              ) : (
                <span className="type-page-title">{nameA}</span>
              )}
              <span className="text-sm font-normal text-[var(--color-text-muted)]">vs</span>
              {fbId ? (
                <Link
                  to={`/fighters/${fbId}`}
                  className={`type-page-title hover:text-[var(--color-primary)] transition-colors ${
                    hasPred
                      ? !predAWins
                        ? 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
                        : 'text-[var(--color-text-muted)]'
                      : winnerId === fbId
                        ? 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
                        : winnerId
                          ? 'text-[var(--color-text-muted)]'
                          : ''
                  }`}
                >
                  {nameB}
                </Link>
              ) : (
                <span className="type-page-title">{nameB}</span>
              )}
            </h1>
            <div className="mt-2 flex justify-center gap-2 flex-wrap items-center">
              {predItem?.is_title_fight && !predItem?.is_interim_title && (
                <Badge variant="warning">Title</Badge>
              )}
              {predItem?.is_interim_title && <Badge variant="warning">Interim</Badge>}
              {predItem?.is_bmf && <Badge variant="warning">BMF</Badge>}
              {/* One text run, so a wrapped line never starts with a separator. */}
              <span className="text-xs text-[var(--color-text-muted)]">
                {[
                  fightDetail.weight_class,
                  predItem?.event_name,
                  predItem?.event_date ? formatDate(predItem.event_date) : null,
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </span>
            </div>
          </div>

          {/* Prediction card */}
          {hasPred && (
            <Card>
              <div className="flex items-center justify-between gap-4">
                <span
                  className={`font-mono text-3xl font-bold tabular-nums ${predAWins ? 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]' : 'text-[var(--color-text-muted)]'}`}
                >
                  {pct(predItem!.win_prob_a)}
                </span>
                <span className="text-xs text-[var(--color-text-muted)]">win prob</span>
                <span
                  className={`font-mono text-3xl font-bold tabular-nums ${!predAWins ? 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]' : 'text-[var(--color-text-muted)]'}`}
                >
                  {pct(predItem!.win_prob_b)}
                </span>
              </div>
              <div className="mt-2 flex justify-center gap-4 font-mono text-sm tabular-nums">
                {methods.map(({ label, value }) => (
                  <span
                    key={label}
                    className={
                      label === topLabel
                        ? 'font-bold text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
                        : 'text-[var(--color-text-muted)] opacity-50'
                    }
                  >
                    {label} {pct(value)}
                  </span>
                ))}
              </div>
              {predItem!.confidence != null && (
                <div className="mt-2 text-center text-xs text-[var(--color-text-muted)]">
                  conviction{' '}
                  <span className="font-mono tabular-nums font-semibold">
                    {pct(predItem!.confidence)}
                  </span>
                </div>
              )}
            </Card>
          )}

          {/* Prediction provenance badge */}
          {predItem?.prediction_source && (
            <div className="flex justify-center">
              {predItem.prediction_source === 'pre_fight_archive' ? (
                <span
                  title="Prediction was frozen before this fight occurred, so no post-fight data was used"
                  className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium bg-[var(--color-success)]/10 text-[var(--color-success-light)] dark:text-[var(--color-success)] border border-[var(--color-success)]/20"
                >
                  pre-fight prediction
                </span>
              ) : (
                <span
                  title="Prediction was computed retrospectively from historical data and may reflect post-fight stats"
                  className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium bg-[var(--color-warning)]/10 text-[var(--color-warning-light)] dark:text-[var(--color-warning)] border border-[var(--color-warning)]/20"
                >
                  legacy backfill
                </span>
              )}
            </div>
          )}

          {/* Actual result */}
          {winnerId && (
            <div className={`rounded-lg border p-4 ${resultBg}`}>
              <p className={`type-label mb-2 ${resultBadgeCls}`}>{resultBadge}</p>
              <div className="flex items-center justify-between text-sm">
                <span className="font-semibold">{actualWinnerName}</span>
                <span className="text-[var(--color-text-muted-light)] dark:text-[var(--color-text-muted)]">
                  {fightDetail.method ?? '—'}
                  {fightDetail.round != null ? ` · R${fightDetail.round}` : ''}
                </span>
              </div>
            </div>
          )}

          {/* Style going into the bout, then the model's reasons for the pick shown above.
              Side by side on wide screens, stacked on phones, as on the upcoming fight page. */}
          {predItem &&
            (breakdownLoading ? (
              <div className="grid gap-5 lg:grid-cols-2">
                <Card>
                  <LoadingSkeleton lines={8} />
                </Card>
                <Card>
                  <LoadingSkeleton lines={8} />
                </Card>
              </div>
            ) : !breakdown ? (
              <p className="text-center text-sm text-[var(--color-text-muted)]">
                The style comparison and model breakdown are unavailable right now.
              </p>
            ) : (
              <div className="grid items-start gap-5 lg:grid-cols-2">
                <StyleComparison
                  profile={breakdown.style}
                  note={breakdown.style_note}
                  nameA={nameA}
                  nameB={nameB}
                  lastNameA={fighterA?.last_name}
                  lastNameB={fighterB?.last_name}
                  asOf={predItem.event_date}
                />
                <ModelReasons
                  explanation={breakdown.explanation}
                  note={breakdown.explanation_note}
                  nameA={nameA}
                  nameB={nameB}
                  lastNameA={fighterA?.last_name}
                  lastNameB={fighterB?.last_name}
                  past
                />
              </div>
            ))}

          {/* Tale of the Tape */}
          {(fighterA || fighterB) && (
            <Card
              header={
                <span className="type-label text-[var(--color-text-muted)]">Tale of the Tape</span>
              }
            >
              <TaleOfTape a={fighterA} b={fighterB} nameA={nameA} nameB={nameB} />
            </Card>
          )}

          {/* Recent fights */}
          {(faId || fbId) && (
            <Card
              header={
                <span className="type-label text-[var(--color-text-muted)]">Recent Fights</span>
              }
            >
              <div className="grid grid-cols-2 gap-x-4 gap-y-6 sm:gap-x-6">
                <div>
                  <p className="mb-3 text-xs font-semibold text-[var(--color-text-muted)]">
                    {nameA}
                  </p>
                  {!faId ? (
                    <p className="text-xs text-[var(--color-text-muted)]">No history</p>
                  ) : !fightsA ? (
                    <LoadingSkeleton lines={3} />
                  ) : fightsA.data.length === 0 ? (
                    <p className="text-xs text-[var(--color-text-muted)]">No history</p>
                  ) : (
                    <RecentFightMini fights={fightsA.data} viewingFighterId={faId} />
                  )}
                </div>
                <div>
                  <p className="mb-3 text-xs font-semibold text-[var(--color-text-muted)]">
                    {nameB}
                  </p>
                  {!fbId ? (
                    <p className="text-xs text-[var(--color-text-muted)]">No history</p>
                  ) : !fightsB ? (
                    <LoadingSkeleton lines={3} />
                  ) : fightsB.data.length === 0 ? (
                    <p className="text-xs text-[var(--color-text-muted)]">No history</p>
                  ) : (
                    <RecentFightMini fights={fightsB.data} viewingFighterId={fbId} />
                  )}
                </div>
              </div>
            </Card>
          )}
        </div>
      )}
    </div>
  )
}
