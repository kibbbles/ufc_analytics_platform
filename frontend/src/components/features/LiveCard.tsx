import { useState } from 'react'
import { Badge } from '@components/common'
import type { LiveBout, LiveEvent, LiveResult, LiveSection, UpcomingFight } from '@t/api'
import {
  isRevealed,
  loadReveal,
  revealBout,
  revealSection,
  saveReveal,
  setAll,
  type RevealState,
} from '@utils/spoilers'
import UpcomingFightCard from './UpcomingFightCard'

interface Props {
  live: LiveEvent
  fights: UpcomingFight[]
}

const MUTED = 'text-[var(--color-text-muted)]'
const SECONDARY = 'text-[var(--color-text-secondary-light)] dark:text-[var(--color-text-secondary)]'
const PRIMARY_TEXT = 'text-[var(--color-text-primary-light)] dark:text-[var(--color-text-primary)]'
const WARNING_TEXT = 'text-[var(--color-warning-light)] dark:text-[var(--color-warning)]'
// 44px minimum touch target, with an explicit active state for touch screens.
const SMALL_BUTTON =
  'min-h-[44px] rounded border border-[var(--color-border)] px-3 text-xs font-semibold ' +
  `${SECONDARY} transition-colors hover:border-[var(--color-primary)] hover:text-[var(--color-primary)] ` +
  'active:border-[var(--color-primary)] active:text-[var(--color-primary)]'

function localTime(iso: string | null): string {
  if (!iso) return ''
  return new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
}

function boutKey(b: LiveBout): string {
  return b.upcoming_fight_id ?? `${b.fighter_a_name} vs ${b.fighter_b_name}`
}

function StatusPill({ bout }: { bout: LiveBout }) {
  switch (bout.status) {
    case 'in_progress':
      return (
        <Badge variant="primary">
          In progress{bout.live_round ? ` · R${bout.live_round}` : ''}
        </Badge>
      )
    case 'final':
      return <Badge>Final</Badge>
    case 'pending':
      return <Badge variant="warning">Result pending</Badge>
    case 'cancelled':
      return <Badge>Cancelled</Badge>
    case 'off_card':
      return <Badge>Off the card</Badge>
    default:
      return <Badge>Upcoming</Badge>
  }
}

function resultLine(r: LiveResult): string {
  const when = r.end_round ? ` · R${r.end_round}${r.end_time ? ` ${r.end_time}` : ''}` : ''
  const how = r.method ? ` · ${r.method}` : ''
  if (r.outcome === 'draw') return `Draw${how}${when}`
  if (r.outcome === 'no_contest') return `No contest${how}${when}`
  return `${r.winner_name ?? 'Winner unknown'} won${how}${when}`
}

/** Did the model's pick win? null when there is no pick or no winner (draw, no-contest). */
function modelCalled(fight: UpcomingFight | undefined, r: LiveResult): boolean | null {
  const p = fight?.prediction
  if (!p || p.win_prob_a == null || p.win_prob_b == null || r.outcome !== 'win' || !r.winner_side)
    return null
  return (p.win_prob_a >= p.win_prob_b ? 'a' : 'b') === r.winner_side
}

function LiveStrip({
  bout,
  fight,
  revealed,
  onReveal,
}: {
  bout: LiveBout
  fight: UpcomingFight | undefined
  revealed: boolean
  onReveal: () => void
}) {
  const r = bout.result
  const called = r ? modelCalled(fight, r) : null
  return (
    // Status on its own line, then whatever goes with it (the reveal button, the
    // result and model check, or a note), so every bout reads the same way
    // whatever the length of its result line.
    <div className="flex min-h-[44px] flex-col items-center justify-center gap-1.5 pb-3 text-center text-xs">
      <StatusPill bout={bout} />
      {bout.status === 'final' && r && !revealed && (
        <button type="button" onClick={onReveal} className={SMALL_BUTTON}>
          Show result
        </button>
      )}
      {bout.status === 'final' && r && revealed && (
        <>
          <div className="flex flex-wrap items-center justify-center gap-x-2 gap-y-1">
            <span className={`font-medium ${PRIMARY_TEXT}`}>{resultLine(r)}</span>
            {called !== null && (
              <Badge variant={called ? 'success' : 'danger'}>
                {called ? '✓ Model pick' : '✗ Model pick'}
              </Badge>
            )}
          </div>
          <span className={r.cross_checked ? MUTED : WARNING_TEXT}>
            {r.cross_checked ? 'Cross-checked with ESPN' : 'Not cross-checked: UFC.com only'}
          </span>
          {r.corrected_at && (
            <span className={WARNING_TEXT}>Corrected by UFC.com at {localTime(r.corrected_at)}</span>
          )}
        </>
      )}
      {bout.note && bout.status !== 'final' && <span className={MUTED}>{bout.note}</span>}
    </div>
  )
}

function SectionHeader({
  section,
  bouts,
  revealed,
  onReveal,
}: {
  section: LiveSection
  bouts: LiveBout[]
  revealed: boolean
  onReveal: () => void
}) {
  const anyFinal = bouts.some(b => b.status === 'final')
  const settled = bouts.every(b => ['final', 'cancelled', 'off_card'].includes(b.status))
  const underway = !settled && bouts.some(b => b.status !== 'upcoming')
  return (
    <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-border)] pb-2 first:mt-0">
      <div className="flex items-baseline gap-2">
        <h3 className="text-xs font-bold uppercase tracking-wide">{section.label}</h3>
        <span className={`font-mono text-xs tabular-nums ${SECONDARY}`}>
          {localTime(section.starts_at)}
        </span>
        {underway && (
          <span className="text-xs font-semibold text-[var(--color-primary)]">Under way</span>
        )}
        {settled && <span className={`text-xs ${MUTED}`}>Finished</span>}
      </div>
      {anyFinal && !revealed && (
        <button type="button" onClick={onReveal} className={SMALL_BUTTON}>
          Reveal {section.label.toLowerCase()}
        </button>
      )}
    </div>
  )
}

/**
 * The fight card during an event: section start times, each bout's status,
 * and results that stay hidden until the viewer asks for them.
 */
export default function LiveCard({ live, fights }: Props) {
  const [reveal, setReveal] = useState<RevealState>(() => loadReveal(live.event_id))
  const update = (next: RevealState) => {
    setReveal(next)
    saveReveal(live.event_id, next)
  }
  const byId = new Map(fights.map(f => [f.id, f]))
  const anyFinal = live.bouts.some(b => b.status === 'final')

  // Bouts in API order, grouped under their section; sections in API order (main card first).
  const groups = live.sections.map(s => ({
    section: s,
    bouts: live.bouts.filter(b => b.section === s.key),
  }))
  const unsectioned = live.bouts.filter(b => !live.sections.some(s => s.key === b.section))

  const renderBout = (b: LiveBout, sectionKey: string | null) => {
    const fight = b.upcoming_fight_id ? byId.get(b.upcoming_fight_id) : undefined
    const key = boutKey(b)
    return (
      <div key={key}>
        {fight ? (
          <UpcomingFightCard fight={fight} />
        ) : (
          <div className="border-t border-[var(--color-border)] px-1 py-3 text-center">
            <p className={`text-sm font-medium ${PRIMARY_TEXT}`}>
              {b.fighter_a_name} <span className={`font-normal ${MUTED}`}>vs</span>{' '}
              {b.fighter_b_name}
            </p>
          </div>
        )}
        <LiveStrip
          bout={b}
          fight={fight}
          revealed={isRevealed(reveal, key, sectionKey)}
          onReveal={() => update(revealBout(reveal, key))}
        />
      </div>
    )
  }

  return (
    <div>
      <div className="mb-3 rounded-md bg-[var(--color-border)]/20 px-3 py-2 text-center">
        <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1">
          <span className={`text-xs font-semibold ${PRIMARY_TEXT}`}>
            {live.state === 'complete'
              ? 'Card finished'
              : live.state === 'live'
                ? 'Live'
                : 'Fight day'}
            {' · '}
            {reveal.all ? 'results shown' : 'results hidden'}
          </span>
          {anyFinal && (
            <button
              type="button"
              onClick={() => update(setAll(reveal, !reveal.all))}
              className={SMALL_BUTTON}
            >
              {reveal.all ? 'Hide all results' : 'Reveal all results'}
            </button>
          )}
        </div>
        <p className={`mt-1 text-xs ${MUTED}`}>
          Live results are provisional until the official stats are posted after the event.
        </p>
      </div>

      {live.updates_paused && (
        <div
          role="status"
          className="mb-3 rounded-md border border-[var(--color-warning)]/30 bg-[var(--color-warning)]/10 px-3 py-2 text-center text-xs text-[var(--color-warning-light)] dark:text-[var(--color-warning)]"
        >
          Live updates paused: UFC.com is not responding. Results pending.
        </div>
      )}

      {groups.map(({ section, bouts }) =>
        bouts.length === 0 ? null : (
          <section key={section.key}>
            <SectionHeader
              section={section}
              bouts={bouts}
              revealed={reveal.all || reveal.sections.includes(section.key)}
              onReveal={() => update(revealSection(reveal, section.key))}
            />
            {bouts.map(b => renderBout(b, section.key))}
          </section>
        ),
      )}
      {unsectioned.map(b => renderBout(b, null))}
    </div>
  )
}
