import { config } from '../config'
import { get, post } from './http'
import { nonDefaultMechanisms } from '../r2Mechanisms'
import type { R2Answer, R2Mechanisms, R2ServiceStatus } from '../types'

/** A corpus document a citation points at: its title, source page (https only) and first part of text. */
export interface R2Doc {
  doc_id: string
  title: string
  url: string | null
  excerpt: string
}

/** POST /r2/ask: one question to the Round-2 agent; the record carries its trace.
 *  Errors (503 TigerGraph/LLM unavailable, 500 agent failure) throw ApiError — never a fake answer. */
export async function askRound2(question: string, mechanisms?: R2Mechanisms): Promise<R2Answer> {
  if (config.useMockApi) {
    throw new Error('The Round 2 agent needs the live backend (VITE_USE_MOCK_API is on).')
  }
  const body: Record<string, unknown> = { question, backend: 'tigergraph' }
  const changed = mechanisms ? nonDefaultMechanisms(mechanisms) : {}
  if (Object.keys(changed).length > 0) body.mechanisms = changed  // only what leaves the submitted defaults
  return post<R2Answer>('/r2/ask', body)
}

/** GET /r2/doc/{id}: read-only; reads the corpus, makes no model or TigerGraph call. */
export async function fetchRound2Doc(docId: string): Promise<R2Doc> {
  return get<R2Doc>(`/r2/doc/${encodeURIComponent(docId)}`)
}

/** GET /r2/submission/public: the committed public answers as submitted, read-only (no agent run). */
export async function loadRound2Submission(): Promise<R2Answer[]> {
  return get<R2Answer[]>('/r2/submission/public')
}

/** GET /r2/status: the schema state and whether the optional vector_search switch is available. */
export async function fetchRound2Status(): Promise<R2ServiceStatus> {
  return get<R2ServiceStatus>('/r2/status')
}
