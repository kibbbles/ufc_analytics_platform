import { describe, expect, it } from 'vitest'
import type { LiveBout, LiveEvent, LiveResult } from '@t/api'
import {
  cardStatusLabel,
  correctionChange,
  nowOrNext,
  roundLabel,
  sectionStarted,
} from './liveCard'

function bout(
  name: string,
  status: LiveBout['status'],
  live_round: number | null = null,
  between_rounds = false,
): LiveBout {
  return {
    upcoming_fight_id: name,
    section: 'Main',
    fighter_a_name: name,
    fighter_b_name: `${name} opponent`,
    status,
    live_round,
    between_rounds,
    has_prediction: true,
    result: null,
    note: null,
  }
}

function event(bouts: LiveBout[], extra: Partial<LiveEvent> = {}): LiveEvent {
  return {
    event_id: 'E1',
    event_name: 'Test card',
    now: '2026-12-12T20:00:00Z',
    state: 'live',
    updates_paused: false,
    provisional: true,
    last_polled_at: null,
    sections: [
      { key: 'Main', label: 'Main card', starts_at: '2026-12-13T03:00:00Z' },
      { key: 'Prelims1', label: 'Prelims', starts_at: '2026-12-13T01:00:00Z' },
    ],
    bouts,
    ...extra,
  }
}

describe('nowOrNext', () => {
  it('points at the bout in progress', () => {
    const r = nowOrNext(
      event([
        bout('Main event', 'upcoming'),
        bout('Opener', 'in_progress', 2),
        bout('Earlier', 'final'),
      ]),
    )
    expect(r?.kind).toBe('now')
    expect(r?.bout.fighter_a_name).toBe('Opener')
  })

  it('between bouts, points at the next to start: the last upcoming in card order', () => {
    const r = nowOrNext(
      event([bout('Main event', 'upcoming'), bout('Co-main', 'upcoming'), bout('Opener', 'final')]),
    )
    expect(r).toMatchObject({ kind: 'next', bout: { fighter_a_name: 'Co-main' } })
  })

  it('is empty once nothing is live or next, when the card is over, or while updates are paused', () => {
    expect(nowOrNext(event([bout('A', 'final'), bout('B', 'cancelled')]))).toBeNull()
    expect(nowOrNext(event([bout('A', 'upcoming')], { state: 'complete' }))).toBeNull()
    expect(nowOrNext(event([bout('A', 'upcoming')], { updates_paused: true }))).toBeNull()
  })
})

describe('cardStatusLabel', () => {
  it('says when the card starts, in the given time zone, until a bout starts', () => {
    expect(cardStatusLabel(event([bout('A', 'upcoming')]), 'America/New_York')).toBe(
      'Starts 8:00 PM EST',
    )
  })

  it('says Live once a bout is under way or finished, and Card finished at the end', () => {
    expect(cardStatusLabel(event([bout('A', 'upcoming'), bout('B', 'in_progress')]))).toBe('Live')
    expect(cardStatusLabel(event([bout('A', 'upcoming'), bout('B', 'final')]))).toBe('Live')
    expect(cardStatusLabel(event([bout('A', 'final')], { state: 'complete' }))).toBe(
      'Card finished',
    )
  })

  it('while paused, goes by the clock, since every bout reads pending', () => {
    const before = event([bout('A', 'pending')], { updates_paused: true })
    expect(cardStatusLabel(before, 'UTC')).toBe('Starts 1:00 AM UTC')
    const after = event([bout('A', 'pending')], {
      updates_paused: true,
      now: '2026-12-13T01:30:00Z',
    })
    expect(cardStatusLabel(after)).toBe('Live')
  })

  it('falls back to Fight day with no section times', () => {
    expect(cardStatusLabel(event([bout('A', 'upcoming')], { sections: [] }))).toBe('Fight day')
  })
})

describe('correctionChange', () => {
  const result: LiveResult = {
    outcome: 'win',
    winner_side: 'a',
    winner_name: 'Abdul Hussein',
    method: 'Decision - Unanimous',
    end_round: 3,
    end_time: '5:00',
    cross_checked: true,
    corrected_at: '2026-12-12T22:54:00Z',
    previous: null,
  }
  const was = {
    outcome: 'win' as const,
    winner_name: 'Abdul Hussein',
    method: 'Decision - Split',
    end_round: 3,
    end_time: '5:00',
  }

  it('names only what changed', () => {
    expect(correctionChange(result, was)).toBe('was split decision, now unanimous decision')
  })

  it('names a changed winner, and a changed round and time', () => {
    expect(
      correctionChange(result, {
        ...was,
        winner_name: 'Hecher Sosa',
        method: 'Decision - Unanimous',
      }),
    ).toBe('was Hecher Sosa winning, now Abdul Hussein winning')
    expect(
      correctionChange(
        { ...result, method: 'KO/TKO', end_round: 2, end_time: '4:01' },
        { ...was, method: 'KO/TKO', end_round: 1, end_time: '4:59' },
      ),
    ).toBe('was R1 4:59, now R2 4:01')
  })

  it('reads a draw and a no contest as such', () => {
    expect(
      correctionChange(
        { ...result, outcome: 'no_contest', winner_name: null, winner_side: null },
        was,
      ),
    ).toBe('was Abdul Hussein winning, split decision, now a no contest, unanimous decision')
  })

  it('is null when nothing differs', () => {
    expect(correctionChange(result, { ...was, method: 'Decision - Unanimous' })).toBeNull()
  })
})

describe('sectionStarted', () => {
  const ev = (now: string) => ({
    event_id: 'E',
    event_name: null,
    now,
    state: 'live' as const,
    updates_paused: false,
    provisional: true,
    last_polled_at: null,
    sections: [
      { key: 'prelims', label: 'Prelims', starts_at: '2026-12-13T00:00:00Z' },
      { key: 'main', label: 'Main card', starts_at: null },
    ],
    bouts: [],
  })
  it('locks a section once the live clock passes its start, and never one without a start time', () => {
    expect(sectionStarted(ev('2026-12-12T23:59:59Z'), 'prelims')).toBe(false)
    expect(sectionStarted(ev('2026-12-13T00:00:00Z'), 'prelims')).toBe(true)
    expect(sectionStarted(ev('2026-12-13T05:00:00Z'), 'main')).toBe(false)
    expect(sectionStarted(ev('2026-12-13T05:00:00Z'), null)).toBe(false)
  })
})

describe('roundLabel', () => {
  it('names the round under way', () => expect(roundLabel(bout('A', 'in_progress', 2))).toBe('R2'))
  it('says After R1 in the rest after round 1', () =>
    expect(roundLabel(bout('A', 'in_progress', 1, true))).toBe('After R1'))
  it('is empty before round 1 and once the bout is over', () => {
    expect(roundLabel(bout('A', 'in_progress'))).toBeNull()
    expect(roundLabel(bout('A', 'final', 3, true))).toBeNull()
  })
})
