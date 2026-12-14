import { describe, expect, it } from 'vitest'
import type { LiveEvent } from '@t/api'
import { IDLE_POLL_MS, LIVE_POLL_MS, pollDelay } from './useLiveEvent'

const ev = (state: LiveEvent['state']) => ({ state }) as LiveEvent

describe('pollDelay', () => {
  it('asks every 10 s while the card is live', () => {
    expect(LIVE_POLL_MS).toBe(10_000)
    expect(pollDelay(ev('live'))).toBe(LIVE_POLL_MS)
  })

  it('asks every 30 s before the card, after it, and with no data yet', () => {
    expect(IDLE_POLL_MS).toBe(30_000)
    expect(pollDelay(ev('not_started'))).toBe(IDLE_POLL_MS)
    expect(pollDelay(ev('complete'))).toBe(IDLE_POLL_MS)
    expect(pollDelay(null)).toBe(IDLE_POLL_MS)
  })
})
