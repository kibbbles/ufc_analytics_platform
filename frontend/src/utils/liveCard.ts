import type { LiveBout, LiveEvent, LivePreviousResult, LiveResult } from '@t/api'

/** The bout to point a viewer at: the one in progress, else the next to start, else none. */
export function nowOrNext(live: LiveEvent): { kind: 'now' | 'next'; bout: LiveBout } | null {
  if (live.state === 'complete' || live.updates_paused) return null
  // Bouts come main event first and are fought in reverse, so scan from the end.
  const inOrder = [...live.bouts].reverse()
  const now = inOrder.find(b => b.status === 'in_progress')
  if (now) return { kind: 'now', bout: now }
  const next = inOrder.find(b => b.status === 'upcoming')
  return next ? { kind: 'next', bout: next } : null
}

/** The banner's first words: when the card starts, then Live, then finished. */
export function cardStatusLabel(live: LiveEvent, timeZone?: string): string {
  if (live.state === 'complete') return 'Card finished'
  const first = live.sections
    .map(s => s.starts_at)
    .filter((t): t is string => t !== null)
    .sort()[0]
  // While updates are paused every unfinished bout reads "pending", so the
  // statuses can't say whether the card has started: the clock decides.
  const started = live.updates_paused
    ? first !== undefined && Date.parse(live.now) >= Date.parse(first)
    : live.bouts.some(
        b => b.status === 'in_progress' || b.status === 'final' || b.status === 'pending',
      )
  if (started) return 'Live'
  if (!first) return 'Fight day'
  const time = new Date(first).toLocaleTimeString([], {
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
    timeZone,
  })
  return `Starts ${time}`
}

const METHOD_WORDS: Record<string, string> = {
  'Decision - Unanimous': 'unanimous decision',
  'Decision - Split': 'split decision',
  'Decision - Majority': 'majority decision',
  Submission: 'submission',
}

function methodWords(m: string | null): string {
  return m ? (METHOD_WORDS[m] ?? m) : 'no method'
}

function outcomeWords(r: { outcome: string | null; winner_name: string | null }): string {
  if (r.outcome === 'draw') return 'a draw'
  if (r.outcome === 'no_contest') return 'a no contest'
  return `${r.winner_name ?? 'an unknown winner'} winning`
}

function whenWords(r: { end_round: number | null; end_time: string | null }): string {
  return r.end_round ? `R${r.end_round}${r.end_time ? ` ${r.end_time}` : ''}` : 'no round'
}

/**
 * What a correction changed, naming only the parts that differ:
 * "was split decision, now unanimous decision". Null when nothing differs.
 */
export function correctionChange(now: LiveResult, was: LivePreviousResult): string | null {
  const before: string[] = []
  const after: string[] = []
  if (now.outcome !== was.outcome || now.winner_name !== was.winner_name) {
    before.push(outcomeWords(was))
    after.push(outcomeWords(now))
  }
  if (now.method !== was.method) {
    before.push(methodWords(was.method))
    after.push(methodWords(now.method))
  }
  if (now.end_round !== was.end_round || now.end_time !== was.end_time) {
    before.push(whenWords(was))
    after.push(whenWords(now))
  }
  if (before.length === 0) return null
  return `was ${before.join(', ')}, now ${after.join(', ')}`
}

/** A section has started once the live clock passes its start time; its picks and bets are then locked. */
export function sectionStarted(live: LiveEvent, sectionKey: string | null): boolean {
  const s = live.sections.find(x => x.key === sectionKey)
  return !!s?.starts_at && Date.parse(live.now) >= Date.parse(s.starts_at)
}

/** "R2" while a round is under way, "After R1" in the rest after it; null with no round yet. */
export function roundLabel(
  b: Pick<LiveBout, 'status' | 'live_round' | 'between_rounds'>,
): string | null {
  if (b.status !== 'in_progress' || !b.live_round) return null
  return b.between_rounds ? `After R${b.live_round}` : `R${b.live_round}`
}
