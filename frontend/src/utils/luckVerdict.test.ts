import { describe, expect, it } from 'vitest'
import { luckVerdict, PRESETS } from './betting'

describe('luckVerdict', () => {
  it('says crossing the luck line can still be chance across many strategies', () => {
    expect(luckVerdict(900, 800)).toBe(
      `this is bigger than normal luck, though with ${PRESETS.length} strategies a couple are expected to cross that line by chance.`,
    )
    expect(luckVerdict(-900, 800)).toMatch(/^this is bigger than normal luck, though/)
  })
  it('says a profit inside the line could still be luck', () => {
    expect(luckVerdict(500, 800)).toBe('this could still be luck.')
  })
})
