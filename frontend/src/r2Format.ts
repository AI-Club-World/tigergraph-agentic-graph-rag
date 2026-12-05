import { num } from './format'
import type { R2TraceStep } from './types'

/** The first sentence of a Round-2 explanation, capped: the one-line reason for the status. */
export function whyLine(explanation: string): string {
  const text = explanation.trim()
  if (!text) return ''
  const first = text.split(/(?<=[.!?])\s+/)[0] ?? text
  return first.length > 220 ? `${first.slice(0, 217).trimEnd()}…` : first
}

/** A readable message for an error: TigerGraph's non-JSON reply means a paused workspace, not a bug. */
export function describeError(e: unknown): string {
  const message = e instanceof Error ? e.message : 'Could not reach the API'
  if (/non-json|workspace paused|is the workspace paused/i.test(message)) {
    return `TigerGraph is paused or unreachable. Resume the TigerGraph workspace, then ask again. (${message})`
  }
  if (e instanceof TypeError) return `The API is not reachable at the moment (${message}). Is the backend running?`
  return message
}


/** Which stage the agent is in, from the steps recorded so far. */
export function stageHint(steps: R2TraceStep[]): string {
  const last = steps[steps.length - 1]
  if (!last) return 'Starting: the agent is planning which TigerGraph queries to run…'
  if (last.tigergraph) return `Read ${num(last.rows ?? 0)} rows with ${last.query ?? last.tool}; the model is reading them…`
  if (last.tool === 'plan') return 'Planned; calling the first TigerGraph query…'
  return `Step ${last.step} done (${last.tool}); choosing the next query or writing the answer…`
}


/** The shell commands that reproduce an answer from the shipped files. The question text is never put in: the
 *  hidden questions file is named by path only. */
export function replayCommands(set: 'public' | 'hidden', qid: string): string {
  const file = set === 'hidden' ? 'questions_hidden.jsonl' : 'questions_public.jsonl'
  const live =
    `cd backend && python3 -m ogr.cli r2-run --questions ../docs/round-2/data/${file} \\\n` +
    `  --out /tmp/repro.jsonl --qids ${qid} --query-log /tmp/repro_tg_log.jsonl`
  if (set === 'public') return `# live: the model answers again (wording can differ from the submitted run)\n${live}`
  return (
    `# live: the model answers again (wording can differ from the submitted run)\n${live}\n\n` +
    `# replay: the recorded model responses of the submitted run, TigerGraph still live\n` +
    `cd backend && R2_LLM_CACHE=replay R2_LLM_CACHE_STRICT=1 \\\n` +
    `  R2_LLM_CACHE_FILE=../submission/round-2/llm_cache_hidden.jsonl \\\n` +
    `  python3 -m ogr.cli r2-run --questions ../docs/round-2/data/${file} \\\n` +
    `  --out /tmp/repro.jsonl --qids ${qid} --query-log /tmp/repro_tg_log.jsonl`
  )
}

