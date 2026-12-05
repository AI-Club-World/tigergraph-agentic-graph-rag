import { beforeEach, describe, expect, it } from 'vitest'
import { getRound, reloadRound, ROUND_STORAGE_KEY, setRound } from './useRound'

beforeEach(() => {
  localStorage.clear()
  reloadRound()
})

describe('round store', () => {
  it('defaults to Round 2', () => {
    expect(getRound()).toBe('round2')
  })
  it('keeps the choice in localStorage and reads it back', () => {
    setRound('round1')
    expect(localStorage.getItem(ROUND_STORAGE_KEY)).toBe('round1')
    reloadRound()
    expect(getRound()).toBe('round1')
  })
  it('treats anything unknown as Round 2', () => {
    localStorage.setItem(ROUND_STORAGE_KEY, 'bogus')
    reloadRound()
    expect(getRound()).toBe('round2')
  })
})
