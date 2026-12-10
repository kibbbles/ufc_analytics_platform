import { beforeEach, describe, expect, it } from 'vitest'
import {
  EMPTY_REVEAL,
  isRevealed,
  loadReveal,
  revealBout,
  revealSection,
  saveReveal,
  setAll,
} from './spoilers'

// Tests run in Node, which has no localStorage; a Map stands in for it.
const store = new Map<string, string>()
globalThis.localStorage = {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
  clear: () => store.clear(),
  key: (i: number) => [...store.keys()][i] ?? null,
  get length() {
    return store.size
  },
} as Storage

describe('spoiler-safe reveal state', () => {
  beforeEach(() => localStorage.clear())

  it('hides every result by default', () => {
    expect(isRevealed(loadReveal('E1'), 'F1', 'Main')).toBe(false)
  })

  it('reveals one bout without revealing its section', () => {
    const s = revealBout(EMPTY_REVEAL, 'F1')
    expect(isRevealed(s, 'F1', 'Prelims1')).toBe(true)
    expect(isRevealed(s, 'F2', 'Prelims1')).toBe(false)
  })

  it('reveals a whole section and nothing in other sections', () => {
    const s = revealSection(EMPTY_REVEAL, 'Prelims1')
    expect(isRevealed(s, 'F7', 'Prelims1')).toBe(true)
    expect(isRevealed(s, 'F1', 'Main')).toBe(false)
  })

  it('hide all clears earlier per-bout and per-section reveals', () => {
    const s = setAll(revealSection(revealBout(EMPTY_REVEAL, 'F1'), 'Main'), false)
    expect(isRevealed(s, 'F1', 'Main')).toBe(false)
  })

  it('remembers choices per event', () => {
    saveReveal('E1', revealBout(EMPTY_REVEAL, 'F1'))
    expect(isRevealed(loadReveal('E1'), 'F1', null)).toBe(true)
    expect(isRevealed(loadReveal('E2'), 'F1', null)).toBe(false)
  })

  it('treats corrupt stored state as nothing revealed', () => {
    localStorage.setItem('kabes-maybes:reveal:E1', '{"all":"yes","bouts":"F1"}')
    expect(loadReveal('E1')).toEqual(EMPTY_REVEAL)
  })
})
