/**
 * Where the odds calculator lives, and which clicks keep it open on desktop.
 *
 * On desktop the calculator stays open while you move between the Upcoming
 * page and its fights' pages, and closes when you go anywhere else. On a phone
 * any tap outside it still closes it.
 */

const CALCULATOR_PATH = /^\/upcoming(?:\/fights\/[^/]+)?\/?$/

/** The Upcoming page or an upcoming fight's page. */
export function isCalculatorPath(pathname: string): boolean {
  return CALCULATOR_PATH.test(pathname)
}

/** Desktop means no coarse (touch) pointer, the same test as keepAboveKeyboard. */
export function isDesktop(): boolean {
  return !window.matchMedia?.('(pointer: coarse)').matches
}

/**
 * Whether a click on `target` moves around the Upcoming pages: an event's
 * header (marked data-keeps-calculator), or a link to the Upcoming page or to
 * an upcoming fight's page.
 */
export function keepsCalculatorOpen(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false
  if (target.closest('[data-keeps-calculator]')) return true
  const link = target.closest<HTMLAnchorElement>('a[href]')
  if (!link) return false
  const url = new URL(link.href, window.location.href)
  return url.origin === window.location.origin && isCalculatorPath(url.pathname)
}
