import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nonDefaultMechanisms, R2_MECHANISM_DEFAULTS } from '../r2Mechanisms'
import { askRound2 } from './r2Service'
import * as http from './http'

vi.mock('./http')
vi.mock('../config', () => ({ config: { useMockApi: false, apiBaseUrl: '' } }))
const mocked = vi.mocked(http)

beforeEach(() => vi.resetAllMocks())

describe('nonDefaultMechanisms', () => {
  it('is empty for the defaults', () => {
    expect(nonDefaultMechanisms({ ...R2_MECHANISM_DEFAULTS })).toEqual({})
  })
  it('names only the switches that differ', () => {
    expect(nonDefaultMechanisms({ probe_hygiene: true, graph_off: true, vector_search: false })).toEqual({ graph_off: true })
    expect(nonDefaultMechanisms({ probe_hygiene: false, graph_off: false, vector_search: true })).toEqual({
      probe_hygiene: false,
      vector_search: true,
    })
  })
})

describe('askRound2 request body', () => {
  it('sends no mechanisms when everything is at the submitted defaults', async () => {
    mocked.post.mockResolvedValue({})
    await askRound2('q', { ...R2_MECHANISM_DEFAULTS })
    expect(mocked.post).toHaveBeenCalledWith('/r2/ask', { question: 'q', backend: 'tigergraph' })
  })
  it('sends only the non-default switches', async () => {
    mocked.post.mockResolvedValue({})
    await askRound2('q', { probe_hygiene: true, graph_off: true, vector_search: false })
    expect(mocked.post).toHaveBeenCalledWith('/r2/ask', {
      question: 'q',
      backend: 'tigergraph',
      mechanisms: { graph_off: true },
    })
  })
})
