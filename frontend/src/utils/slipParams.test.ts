import { describe, expect, it } from 'vitest'
import { DEFAULT_STAKE, DEFAULT_STRATEGY, PRESETS } from './betting'
import { SLIP_KEYS, paramsToSlip, sameStrategy, slipToParams, type SlipState } from './slipParams'

const fresh = (): SlipState => ({ ...DEFAULT_STRATEGY, wc: '', stake: DEFAULT_STAKE })
const url = (o: Record<string, string | null>) =>
  new URLSearchParams(Object.entries(o).filter((e): e is [string, string] => e[1] != null))

describe('slipToParams and paramsToSlip', () => {
  it('writes nothing for the default builder', () => {
    expect(Object.values(slipToParams(fresh(), 'All')).every(v => v == null)).toBe(true)
    expect(Object.keys(slipToParams(fresh(), 'All')).sort()).toEqual([...SLIP_KEYS].sort())
  })

  it('writes a preset as its id and reads it back, for every preset', () => {
    for (const p of PRESETS) {
      const written = slipToParams({ ...p.strategy, wc: '', stake: DEFAULT_STAKE }, 'All')
      if (p.id !== 'vegas-pick') expect(written.preset).toBe(p.id)
      expect(written.back).toBeNull()
      expect(sameStrategy(paramsToSlip(url(written)).slip, p.strategy)).toBe(true)
    }
  })

  it('writes any other strategy field by field and reads the same strategy back', () => {
    const slip: SlipState = {
      sides: ['model', 'young'],
      conv: [10, 40],
      edge: [-5, 15],
      axes: ['striking_offense', 'finishing'],
      lead: 10,
      mine: [0, 100],
      opp: [0, 100],
      cond: ['title', 'oppko'],
      wc: 'Lightweight',
      stake: 120,
    }
    const written = slipToParams(slip, '6M')
    expect(written).toMatchObject({
      preset: null,
      back: 'model,young',
      conv: '10_40',
      edge: '-5_15',
      skills: 'striking_offense,finishing',
      lead: '10',
      when: 'title,oppko',
      wc: 'Lightweight',
      stake: '120',
      range: '6M',
    })
    const read = paramsToSlip(url(written))
    expect(read.range).toBe('6M')
    expect(read.slip).toEqual(slip)
  })

  it('keeps the weight class, stake and range beside a preset', () => {
    const p = PRESETS.find(x => x.id === 'dog-hunter')!
    const read = paramsToSlip(
      url(slipToParams({ ...p.strategy, wc: 'Flyweight', stake: 25 }, '1M')),
    )
    expect(read).toMatchObject({
      range: '1M',
      slip: { wc: 'Flyweight', stake: 25, cond: ['plus150'] },
    })
  })

  it('falls back to defaults on anything unreadable', () => {
    const read = paramsToSlip(
      new URLSearchParams(
        'preset=nope&back=fav,dog,wizard&conv=90_10&edge=x&skills=nope&stake=-3&range=2Y&lead=999',
      ),
    )
    expect(read.range).toBe('All')
    expect(read.slip).toMatchObject({
      sides: ['fav'],
      conv: DEFAULT_STRATEGY.conv,
      edge: DEFAULT_STRATEGY.edge,
      axes: [],
      stake: DEFAULT_STAKE,
      lead: 50,
    })
    expect(paramsToSlip(new URLSearchParams('conv=-20_500')).slip.conv).toEqual([0, 60])
    expect(paramsToSlip(new URLSearchParams('stake=5000')).slip.stake).toBe(1000)
  })
})
