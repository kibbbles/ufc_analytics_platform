import { getStoredItem, setStoredItem } from './localStorage'

/**
 * Which results a viewer has chosen to see on one card. Results are hidden by
 * default; a viewer reveals one bout, a whole section, or the whole card.
 * Kept per event in localStorage, so a refresh does not re-hide what they
 * already chose to see, and nothing is shared with anyone else.
 */
export interface RevealState {
  all: boolean
  sections: string[]
  bouts: string[]
}

export const EMPTY_REVEAL: RevealState = { all: false, sections: [], bouts: [] }

const key = (eventId: string) => `kabes-maybes:reveal:${eventId}`

export function loadReveal(eventId: string): RevealState {
  const stored = getStoredItem<Partial<RevealState>>(key(eventId))
  return {
    all: stored?.all === true,
    sections: Array.isArray(stored?.sections) ? stored.sections : [],
    bouts: Array.isArray(stored?.bouts) ? stored.bouts : [],
  }
}

export function saveReveal(eventId: string, state: RevealState): void {
  setStoredItem(key(eventId), state)
}

export function isRevealed(
  state: RevealState,
  boutKey: string,
  sectionKey: string | null,
): boolean {
  return (
    state.all ||
    state.bouts.includes(boutKey) ||
    (sectionKey !== null && state.sections.includes(sectionKey))
  )
}

export function revealBout(state: RevealState, boutKey: string): RevealState {
  return state.bouts.includes(boutKey) ? state : { ...state, bouts: [...state.bouts, boutKey] }
}

export function revealSection(state: RevealState, sectionKey: string): RevealState {
  return state.sections.includes(sectionKey)
    ? state
    : { ...state, sections: [...state.sections, sectionKey] }
}

export function setAll(state: RevealState, all: boolean): RevealState {
  // Hiding everything clears the per-bout and per-section choices too, so
  // "Hide all" really hides all.
  return all ? { ...state, all: true } : { ...EMPTY_REVEAL }
}
