// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { isCalculatorPath, keepsCalculatorOpen } from './calculatorPaths'

afterEach(() => {
  document.body.innerHTML = ''
})

function el(html: string, selector: string): Element {
  document.body.innerHTML = html
  return document.querySelector(selector)!
}

describe('isCalculatorPath', () => {
  it('is the Upcoming page and upcoming fight pages only', () => {
    expect(isCalculatorPath('/upcoming')).toBe(true)
    expect(isCalculatorPath('/upcoming/')).toBe(true)
    expect(isCalculatorPath('/upcoming/fights/WI9J21')).toBe(true)
    expect(isCalculatorPath('/')).toBe(false)
    expect(isCalculatorPath('/fighters/0d801111')).toBe(false)
    expect(isCalculatorPath('/past-predictions/fights/WI9J21')).toBe(false)
    expect(isCalculatorPath('/upcoming/fights')).toBe(false)
    expect(isCalculatorPath('/upcomingx')).toBe(false)
  })
})

describe('keepsCalculatorOpen', () => {
  it('keeps it open for a link to an upcoming fight, including a click inside the link', () => {
    expect(
      keepsCalculatorOpen(
        el('<a href="/upcoming/fights/F4AGT2"><span>Chokheli</span></a>', 'span'),
      ),
    ).toBe(true)
  })

  it('keeps it open for a link back to the Upcoming page', () => {
    expect(keepsCalculatorOpen(el('<a href="/upcoming">Upcoming</a>', 'a'))).toBe(true)
  })

  it("keeps it open for an event's header", () => {
    expect(
      keepsCalculatorOpen(el('<button data-keeps-calculator><b>UFC 335</b></button>', 'b')),
    ).toBe(true)
  })

  it('closes it for links elsewhere, empty space and other buttons', () => {
    expect(keepsCalculatorOpen(el('<a href="/fighters/0d801111">Adesanya</a>', 'a'))).toBe(false)
    expect(keepsCalculatorOpen(el('<a href="https://example.com/upcoming">x</a>', 'a'))).toBe(false)
    expect(keepsCalculatorOpen(el('<main><p>text</p></main>', 'p'))).toBe(false)
    expect(keepsCalculatorOpen(el('<button>Show all 31 inputs</button>', 'button'))).toBe(false)
    expect(keepsCalculatorOpen(null)).toBe(false)
  })
})
