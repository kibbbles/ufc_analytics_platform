import { useEffect } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useApi } from '@hooks/useApi'
import { upcomingService } from '@services/upcomingService'
import { fightersService } from '@services/fightersService'
import { fightsService } from '@services/fightsService'
import { BackLink, Badge, Card, LoadingSkeleton } from '@components/common'
import TaleOfTape from '@components/features/TaleOfTape'
import RecentFightMini from '@components/features/RecentFightMini'
import StyleComparison from '@components/features/fightBreakdown/StyleComparison'
import ModelReasons from '@components/features/fightBreakdown/ModelReasons'
import OddsCalculator from '@components/features/OddsCalculator'
import { useCalculator } from '@hooks/useCalculator'
import { useBettingAnalytics } from '@hooks/useBettingAnalytics'
import { boutFromFight } from '@utils/calculatorBout'
import { EMPTY } from '@utils/format'

const PRIMARY_TEXT = 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
const SECTION_LABEL = 'type-label text-[var(--color-text-muted)]'

function FighterName({ id, name }: { id: string | null; name: string }) {
  if (!id) return <span className={`type-page-title ${PRIMARY_TEXT}`}>{name}</span>
  return (
    <Link
      to={`/fighters/${id}`}
      className={`type-page-title transition-colors hover:text-[var(--color-primary)] active:text-[var(--color-primary)] ${PRIMARY_TEXT}`}
    >
      {name}
    </Link>
  )
}

export default function UpcomingFightPage() {
  const { id } = useParams<{ id: string }>()

  const { data: fight, loading, error } = useApi(() => upcomingService.getFightById(id!), [id])
  // Separate request: a slow or failed breakdown never holds up the rest of the page.
  const {
    data: breakdown,
    loading: breakdownLoading,
    error: breakdownError,
  } = useApi(() => upcomingService.getFightBreakdown(id!), [id])

  const { data: fighterA } = useApi(
    () =>
      fight?.fighter_a_id ? fightersService.getById(fight.fighter_a_id) : Promise.resolve(null),
    [fight?.fighter_a_id],
  )
  const { data: fighterB } = useApi(
    () =>
      fight?.fighter_b_id ? fightersService.getById(fight.fighter_b_id) : Promise.resolve(null),
    [fight?.fighter_b_id],
  )
  const { data: fightsA } = useApi(
    () =>
      fight?.fighter_a_id
        ? fightsService.getList({ fighter_id: fight.fighter_a_id, page_size: 5 })
        : Promise.resolve(null),
    [fight?.fighter_a_id],
  )
  const { data: fightsB } = useApi(
    () =>
      fight?.fighter_b_id
        ? fightsService.getList({ fighter_id: fight.fighter_b_id, page_size: 5 })
        : Promise.resolve(null),
    [fight?.fighter_b_id],
  )

  // Point the shared calculator at this bout. It keeps whatever was typed for it on
  // the Upcoming page, and stays open if it was open there.
  const { show } = useCalculator()
  // The calculator is a betting feature: it shows only with Betting Analytics on.
  const [bettingOn] = useBettingAnalytics()
  useEffect(() => {
    if (fight) show(boutFromFight(fight))
  }, [fight, show])

  const nameA = fight?.fighter_a_name ?? EMPTY
  const nameB = fight?.fighter_b_name ?? EMPTY

  return (
    <div className="mx-auto max-w-[1100px]">
      {/* Reached some other way (a shared link), it opens Upcoming on this fight's card. */}
      <BackLink to={fight?.event_id ? `/upcoming?event=${fight.event_id}` : '/upcoming'}>
        Upcoming
      </BackLink>

      {loading && (
        <div className="space-y-4">
          <LoadingSkeleton lines={2} />
          <LoadingSkeleton lines={6} />
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-[var(--color-error)]/30 bg-[var(--color-error)]/10 p-6 text-center text-sm text-[var(--color-error-light)] dark:text-[var(--color-error)]">
          {error}
        </div>
      )}

      {fight && bettingOn && <OddsCalculator />}

      {fight && !loading && (
        <div className="flex flex-col gap-5">
          <header className="flex flex-col items-center gap-1.5 text-center">
            <h1 className="flex flex-col items-center gap-0.5 sm:flex-row sm:flex-wrap sm:justify-center sm:gap-3">
              <FighterName id={fight.fighter_a_id} name={nameA} />
              <span className="text-sm font-normal text-[var(--color-text-muted)]">vs</span>
              <FighterName id={fight.fighter_b_id} name={nameB} />
            </h1>
            {(fight.weight_class || fight.is_title_fight || fight.is_bmf) && (
              <div className="flex items-center gap-2">
                {fight.is_title_fight && !fight.is_interim_title && (
                  <Badge variant="warning">Title</Badge>
                )}
                {fight.is_interim_title && <Badge variant="warning">Interim</Badge>}
                {fight.is_bmf && <Badge variant="warning">BMF</Badge>}
                {fight.weight_class && (
                  <span className="text-sm text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]">
                    {fight.weight_class}
                  </span>
                )}
              </div>
            )}
          </header>

          {/* Style first, then the model's reasons: side by side on wide screens, stacked on phones. */}
          {breakdownLoading ? (
            <div className="grid gap-5 lg:grid-cols-2">
              <Card>
                <LoadingSkeleton lines={8} />
              </Card>
              <Card>
                <LoadingSkeleton lines={8} />
              </Card>
            </div>
          ) : breakdownError || !breakdown ? (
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
                lastNameA={fight?.fighter_a_last}
                lastNameB={fight?.fighter_b_last}
              />
              <ModelReasons
                explanation={breakdown.explanation}
                note={breakdown.explanation_note}
                nameA={nameA}
                nameB={nameB}
                lastNameA={fight?.fighter_a_last}
                lastNameB={fight?.fighter_b_last}
              />
            </div>
          )}

          {(fighterA || fighterB) && (
            <Card header={<span className={SECTION_LABEL}>Tale of the Tape</span>}>
              <TaleOfTape a={fighterA} b={fighterB} nameA={nameA} nameB={nameB} />
            </Card>
          )}

          {(fight.fighter_a_id || fight.fighter_b_id) && (
            <Card header={<span className={SECTION_LABEL}>Recent Fights</span>}>
              <div className="grid grid-cols-2 gap-x-4 gap-y-6 sm:gap-x-6">
                {[
                  { fid: fight.fighter_a_id, name: nameA, fights: fightsA },
                  { fid: fight.fighter_b_id, name: nameB, fights: fightsB },
                ].map(({ fid, name, fights }) => (
                  <div key={name}>
                    <p className="mb-3 text-xs font-semibold text-[var(--color-text-muted)]">
                      {name}
                    </p>
                    {!fid ? (
                      <p className="text-xs text-[var(--color-text-muted)]">No history</p>
                    ) : !fights ? (
                      <LoadingSkeleton lines={3} />
                    ) : fights.data.length === 0 ? (
                      <p className="text-xs text-[var(--color-text-muted)]">No history</p>
                    ) : (
                      <RecentFightMini fights={fights.data} viewingFighterId={fid} />
                    )}
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
      )}
    </div>
  )
}
