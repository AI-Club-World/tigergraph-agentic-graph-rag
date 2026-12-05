import { useSyncExternalStore } from 'react'

/** Which round's screens the app shows. Round 2 (the single agentic system) is the default; Round 1's
 *  three-pipeline comparison is hidden unless chosen in Settings. The choice is kept in localStorage. */
export type Round = 'round1' | 'round2'

export const ROUND_STORAGE_KEY = 'ogr-round'

function stored(): Round {
  try {
    return localStorage.getItem(ROUND_STORAGE_KEY) === 'round1' ? 'round1' : 'round2'
  } catch {
    return 'round2' // private browsing or blocked site data: the default
  }
}

let current: Round = stored()
const listeners = new Set<() => void>()

export function getRound(): Round {
  return current
}

export function setRound(next: Round): void {
  current = next
  try {
    localStorage.setItem(ROUND_STORAGE_KEY, next)
  } catch {
    // the choice then lasts for this page load only
  }
  listeners.forEach((l) => l())
}

/** Test helper: re-read the stored value. */
export function reloadRound(): void {
  current = stored()
  listeners.forEach((l) => l())
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useRound(): [Round, (next: Round) => void] {
  const round = useSyncExternalStore(subscribe, getRound, getRound)
  return [round, setRound]
}
