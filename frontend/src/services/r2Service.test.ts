import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nonDefaultMechanisms, R2_MECHANISM_DEFAULTS } from '../r2Mechanisms'
import { askRound2, R2_POLL_MS } from './r2Service'
import * as http from './http'

vi.mock('./http', async (orig) => ({ ...(await orig<typeof import('./http')>()), get: vi.fn(), post: vi.fn() }))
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

const DONE = { state: 'done', steps: [], elapsed_s: 1, result: { qid: 'x' }, error: null }

async function finish<T>(p: Promise<T>): Promise<T> {
  await vi.advanceTimersByTimeAsync(R2_POLL_MS * 10)
  return p
}

describe('askRound2 request body', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('sends no mechanisms when everything is at the submitted defaults', async () => {
    mocked.post.mockResolvedValue({ run_id: 'r1' })
    mocked.get.mockResolvedValue(DONE)
    await finish(askRound2('q', { ...R2_MECHANISM_DEFAULTS }))
    expect(mocked.post).toHaveBeenCalledWith('/r2/ask/start', { question: 'q', backend: 'tigergraph' })
  })
  it('sends only the non-default switches', async () => {
    mocked.post.mockResolvedValue({ run_id: 'r1' })
    mocked.get.mockResolvedValue(DONE)
    await finish(askRound2('q', { probe_hygiene: true, graph_off: true, vector_search: false }))
    expect(mocked.post).toHaveBeenCalledWith('/r2/ask/start', {
      question: 'q',
      backend: 'tigergraph',
      mechanisms: { graph_off: true },
    })
  })
})

describe('askRound2 progress', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('reports the steps while the run goes on and returns the final record', async () => {
    const step = { step: 1, tool: 'plan', tigergraph: false, ms: 5 }
    mocked.post.mockResolvedValue({ run_id: 'r1' })
    mocked.get
      .mockResolvedValueOnce({ state: 'running', steps: [step], elapsed_s: 1, result: null, error: null })
      .mockResolvedValue(DONE)
    const seen: number[] = []
    const answer = await finish(askRound2('q', undefined, (p) => seen.push(p.steps.length)))
    expect(seen).toEqual([1])
    expect(answer).toEqual({ qid: 'x' })
    expect(mocked.get).toHaveBeenCalledWith('/r2/ask/r1')
  })

  it('throws the backend error of the run with its status', async () => {
    mocked.post.mockResolvedValue({ run_id: 'r1' })
    mocked.get.mockResolvedValue({
      state: 'error', steps: [], elapsed_s: 1, result: null,
      error: { status: 503, detail: 'TigerGraph returned non-JSON; is the workspace paused?' },
    })
    const p = askRound2('q').catch((e) => e)
    const e = await finish(p)
    expect(e).toBeInstanceOf(http.ApiError)
    expect(e).toMatchObject({ status: 503, message: expect.stringContaining('paused') })
  })

  it('falls back to the blocking endpoint on a backend without the progress endpoints', async () => {
    mocked.post.mockRejectedValueOnce(new http.ApiError('Not Found', 404)).mockResolvedValueOnce({ qid: 'y' })
    expect(await askRound2('q')).toEqual({ qid: 'y' })
    expect(mocked.post).toHaveBeenLastCalledWith('/r2/ask', { question: 'q', backend: 'tigergraph' })
  })

  it('survives a lost poll but gives up after repeated failures', async () => {
    mocked.post.mockResolvedValue({ run_id: 'r1' })
    mocked.get.mockRejectedValueOnce(new Error('blip')).mockResolvedValue(DONE)
    expect(await finish(askRound2('q'))).toEqual({ qid: 'x' })
    mocked.get.mockReset()
    mocked.get.mockRejectedValue(new Error('down'))
    const e = await finish(askRound2('q').catch((err) => err))
    expect(e).toMatchObject({ message: 'down' })
  })
})
