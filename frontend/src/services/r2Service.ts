import { config } from '../config'
import { ApiError, get, post } from './http'
import { nonDefaultMechanisms } from '../r2Mechanisms'
import type { R2Answer, R2Mechanisms, R2ServiceStatus, R2TraceStep } from '../types'

/** A corpus document a citation points at: its title, source page (https only) and first part of text. */
export interface R2Doc {
  doc_id: string
  title: string
  url: string | null
  excerpt: string
}

/** What the page shows while an answer is being produced: the trace steps recorded so far and the seconds spent. */
export interface R2Progress {
  steps: R2TraceStep[]
  elapsedS: number
}

interface R2RunView {
  state: 'running' | 'done' | 'error'
  steps: R2TraceStep[]
  elapsed_s: number
  result: R2Answer | null
  error: { status: number; detail: string } | null
}

export const R2_POLL_MS = 1000

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

/** Asks one question to the Round-2 agent; the record carries its trace.
 *  The agent runs through POST /r2/ask/start and is polled at GET /r2/ask/{id}, so `onProgress` sees the trace
 *  steps as they are recorded. A backend without those endpoints is asked with POST /r2/ask instead (the same
 *  agent, one blocking call). Errors (503 TigerGraph/LLM unavailable, 500 agent failure) throw ApiError, never a
 *  fake answer. */
export async function askRound2(
  question: string,
  mechanisms?: R2Mechanisms,
  onProgress?: (progress: R2Progress) => void,
): Promise<R2Answer> {
  if (config.useMockApi) {
    throw new Error('The Round 2 agent needs the live backend (VITE_USE_MOCK_API is on).')
  }
  const body: Record<string, unknown> = { question, backend: 'tigergraph' }
  const changed = mechanisms ? nonDefaultMechanisms(mechanisms) : {}
  if (Object.keys(changed).length > 0) body.mechanisms = changed  // only what leaves the submitted defaults
  let runId: string
  try {
    runId = (await post<{ run_id: string }>('/r2/ask/start', body)).run_id
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 405)) return post<R2Answer>('/r2/ask', body)
    throw e
  }
  let failures = 0
  for (;;) {
    await sleep(R2_POLL_MS)
    let view: R2RunView
    try {
      view = await get<R2RunView>(`/r2/ask/${encodeURIComponent(runId)}`)
      failures = 0
    } catch (e) {
      // One lost poll is not a failed answer; the run goes on in the backend.
      if (e instanceof ApiError && e.status === 404) throw new ApiError('The run expired or the backend restarted. Ask again.', 404)
      if (++failures >= 5) throw e
      continue
    }
    if (view.state === 'done' && view.result) return view.result
    if (view.state === 'error') {
      throw new ApiError(view.error?.detail ?? 'The agent failed', view.error?.status ?? 500)
    }
    onProgress?.({ steps: view.steps, elapsedS: view.elapsed_s })
  }
}

/** GET /r2/doc/{id}: read-only; reads the corpus, makes no model or TigerGraph call. */
export async function fetchRound2Doc(docId: string): Promise<R2Doc> {
  return get<R2Doc>(`/r2/doc/${encodeURIComponent(docId)}`)
}

/** GET /r2/submission/public: the committed public answers as submitted, read-only (no agent run). */
export async function loadRound2Submission(): Promise<R2Answer[]> {
  return get<R2Answer[]>('/r2/submission/public')
}

/** GET /r2/submission/hidden: the shipped answers and traces for the hidden set (no question text), read-only. */
export async function loadRound2HiddenSubmission(): Promise<R2Answer[]> {
  return get<R2Answer[]>('/r2/submission/hidden')
}

/** GET /r2/status: the schema state and whether the optional vector_search switch is available. */
export async function fetchRound2Status(): Promise<R2ServiceStatus> {
  return get<R2ServiceStatus>('/r2/status')
}
