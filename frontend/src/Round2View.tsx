import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Notice } from './components/Notice'
import { ms, num } from './format'
import { whyLine } from './r2Format'
import { isDefaultMechanisms, R2_MECHANISM_DEFAULTS } from './r2Mechanisms'
import {
  askRound2,
  fetchRound2Doc,
  fetchRound2Status,
  loadRound2Submission,
  type R2Doc,
} from './services/r2Service'
import type {
  R2Answer,
  R2LlmProvider,
  R2Mechanisms,
  R2MechanismName,
  R2Status,
  R2TraceStep,
  R2VectorStatus,
} from './types'

const MECHANISM_LABEL: Record<R2MechanismName, string> = {
  probe_hygiene: 'Empty-result probe + loop hygiene',
  graph_off: 'Graph traversal off (text search only, ablation)',
  vector_search: 'Vector search (TigerGraph vector index; needs embedding service)',
}

const MECHANISM_HELP: Record<R2MechanismName, string> = {
  probe_hygiene: 'Name-index probe for empty lookups, and repeated-call hygiene in the loop. On by default.',
  graph_off: 'The agent gets only the text tools (text search and read document), not the graph lookup tools. Text search itself still runs as a TigerGraph query. Off by default.',
  vector_search: 'Adds a semantic search tool over the chunk embeddings stored in TigerGraph (vector search). Needs the embedding service; unavailable when the vector index or the service is not reachable. Off by default; not part of the submitted configuration.',
}

const STATUS_LABEL: Record<R2Status, string> = {
  answered: 'Answered',
  partial: 'Partial',
  not_in_corpus: 'Not in corpus',
}

const STATUS_HELP: Record<R2Status, string> = {
  answered: 'Fully supported by the corpus',
  partial: 'Only some parts are in the corpus',
  not_in_corpus: 'Nothing in the corpus answers this',
}

type Mode = 'ask' | 'submission'

/** Connectivity of the configured LLM providers, with the failing ones flagged (the agent skips those). */
export function ProviderStatusLine({ providers }: { providers: R2LlmProvider[] }) {
  if (providers.length === 0) return null
  return (
    <p className="muted small r2-providers" aria-label="LLM provider status">
      LLM providers:{' '}
      {providers.map((p, i) => (
        <span key={p.name}>
          {i > 0 && ' · '}
          <span className={p.healthy === false ? 'tag tag-warn' : 'tag'} title={p.model}>
            {p.name}: {p.healthy === false ? `down (${p.reason ?? 'no answer'})` : p.healthy ? 'ok' : 'not checked'}
          </span>
        </span>
      ))}
    </p>
  )
}

/** Checkboxes for the per-request switches. The defaults are the submitted configuration. */
export function MechanismSwitches({
  value,
  onChange,
  disabled,
  unavailable,
}: {
  value: R2Mechanisms
  onChange: (next: R2Mechanisms) => void
  disabled?: boolean
  /** Switches that cannot be used right now, with the reason shown beside them (never silently ignored). */
  unavailable?: Partial<Record<R2MechanismName, string>>
}) {
  return (
    <fieldset className="r2-switches" disabled={disabled}>
      <legend className="muted small">Mechanisms for this question</legend>
      {(Object.keys(MECHANISM_LABEL) as R2MechanismName[]).map((name) => {
        const reason = unavailable?.[name]
        return (
          <label key={name} className="r2-switch" title={reason ? `Unavailable: ${reason}` : MECHANISM_HELP[name]}>
            <input
              type="checkbox"
              checked={value[name] && !reason}
              disabled={Boolean(reason)}
              onChange={(e) => onChange({ ...value, [name]: e.target.checked })}
            />{' '}
            <span className={reason ? 'muted' : undefined}>{MECHANISM_LABEL[name]}</span>
            {reason && <span className="muted small r2-switch-reason"> (unavailable: {reason})</span>}
          </label>
        )
      })}
    </fieldset>
  )
}

/** The switches a result was produced with, and a plain label when they differ from the submitted defaults. */
export function MechanismBadges({ mechanisms }: { mechanisms: R2Mechanisms }) {
  const nondefault = !isDefaultMechanisms(mechanisms)
  return (
    <div className="r2-switch-badges">
      {(Object.keys(MECHANISM_LABEL) as R2MechanismName[]).map((name) => (
        <span
          key={name}
          className={(mechanisms[name] ?? R2_MECHANISM_DEFAULTS[name]) === R2_MECHANISM_DEFAULTS[name] ? 'tag' : 'tag tag-warn'}
        >
          {MECHANISM_LABEL[name]}: {(mechanisms[name] ?? R2_MECHANISM_DEFAULTS[name]) ? 'on' : 'off'}
        </span>
      ))}
      {nondefault && (
        <p className="muted small r2-nondefault">
          Non-default settings, live model call, not the submitted configuration.
        </p>
      )}
    </div>
  )
}

export function R2StatusBadge({ status }: { status: R2Status }) {
  // The text is the primary signal; colour and the leading mark only reinforce it.
  const mark = { answered: '✓', partial: '◐', not_in_corpus: '∅' }[status]
  return (
    <span className={`r2-status r2-status-${status}`} title={STATUS_HELP[status]}>
      <span aria-hidden="true">{mark}</span> {STATUS_LABEL[status] ?? status}
    </span>
  )
}

function cell(value: unknown): string {
  if (value === null || value === undefined) return ''
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

function isRowList(value: unknown): value is Record<string, unknown>[] {
  return (
    Array.isArray(value) &&
    value.length > 0 &&
    value.every((row) => typeof row === 'object' && row !== null && !Array.isArray(row))
  )
}

/** Text as text, a list of objects as a table, any other JSON as formatted pre. */
export function AnswerBody({ answer }: { answer: unknown }) {
  if (answer === null || answer === undefined || answer === '') {
    return <p className="muted">No answer returned.</p>
  }
  if (typeof answer === 'string') return <p className="r2-answer-text">{answer}</p>
  if (isRowList(answer)) {
    const columns = [...new Set(answer.flatMap((row) => Object.keys(row)))]
    return (
      <div className="r2-table-wrap">
        <table className="matrix r2-table">
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c} scope="col">{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {answer.map((row, i) => (
              <tr key={i}>
                {columns.map((c) => (
                  <td key={c} className="text">{cell(row[c])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )
  }
  if (typeof answer === 'object') return <pre className="r2-pre">{JSON.stringify(answer, null, 2)}</pre>
  return <p className="r2-answer-text">{String(answer)}</p>
}

function params(step: R2TraceStep): string {
  return step.params && Object.keys(step.params).length ? JSON.stringify(step.params) : ''
}

/** One citation: its id, and on demand the corpus document's title, source link and excerpt. */
export function CitationItem({ id }: { id: string }) {
  const [open, setOpen] = useState(false)
  const [doc, setDoc] = useState<{ state: 'idle' | 'loading' | 'ok' | 'error'; value?: R2Doc; message?: string }>({
    state: 'idle',
  })

  async function toggle() {
    const next = !open
    setOpen(next)
    if (next && doc.state === 'idle') {
      setDoc({ state: 'loading' })
      try {
        setDoc({ state: 'ok', value: await fetchRound2Doc(id) })
      } catch (e) {
        setDoc({ state: 'error', message: e instanceof Error ? e.message : 'Could not load the document' })
      }
    }
  }

  return (
    <li className="cite">
      <button type="button" className="cite-toggle" aria-expanded={open} onClick={() => void toggle()}>
        <code>{id}</code> <span className="muted small">{open ? 'Hide excerpt' : 'Show excerpt'}</span>
      </button>
      {open && (
        <div className="r2-doc">
          {doc.state === 'loading' && <p className="muted small">Loading the document…</p>}
          {doc.state === 'error' && <p className="muted small">{doc.message}</p>}
          {doc.state === 'ok' && doc.value && (
            <>
              <p className="r2-doc-title">{doc.value.title}</p>
              {doc.value.url && (
                <p className="small">
                  <a href={doc.value.url} target="_blank" rel="noopener noreferrer">Source page</a>
                </p>
              )}
              <p className="r2-doc-excerpt">{doc.value.excerpt}</p>
            </>
          )}
        </div>
      )}
    </li>
  )
}

export function R2Trace({ steps }: { steps: R2TraceStep[] }) {
  return (
    <ol className="r2-trace" aria-label="Agent trace">
      {steps.map((s) => {
        const tokens = (s.input_tokens ?? 0) + (s.output_tokens ?? 0)
        const hasTokens = s.input_tokens !== undefined || s.output_tokens !== undefined
        return (
          <li key={s.step} className={s.tigergraph ? 'r2-step r2-step-tg' : 'r2-step'}>
            <span className="step-n">{s.step}</span>
            <div className="r2-step-body">
              <div className="r2-step-head">
                <code className="tool">{s.tool}</code>
                <span className={s.tigergraph ? 'tag tag-gain' : 'tag'}>
                  {s.tigergraph ? 'TigerGraph: yes' : 'TigerGraph: no'}
                </span>
                {s.query && <code className="r2-query">{s.query}</code>}
                <span className="r2-step-metrics">
                  {hasTokens && (
                    <span title={`input ${num(s.input_tokens ?? 0)} / output ${num(s.output_tokens ?? 0)}`}>
                      {num(tokens)} tokens
                    </span>
                  )}
                  <span>{ms(s.ms)}</span>
                </span>
              </div>
              {params(s) && <code className="r2-params">{params(s)}</code>}
              {s.rows !== undefined && s.rows !== null && (
                <details className="r2-rows">
                  <summary>{num(s.rows)} rows</summary>
                  <p className="muted small">
                    Row contents are not kept per trace step. The rows the answer uses are shown in the answer above.
                  </p>
                </details>
              )}
              {s.note && <p className="step-notes">{s.note}</p>}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

export function R2Result({ result, mechanisms }: { result: R2Answer; mechanisms?: R2Mechanisms }) {
  // The switches the answer itself reports win; the form's choice is only a fallback for older records.
  const shown = result.mechanisms ?? mechanisms
  const llmCalls = result.trace.filter((s) => s.input_tokens !== undefined || s.output_tokens !== undefined).length
  const tgQueries = result.trace.filter((s) => s.tigergraph).length
  const totals: [string, string][] = [
    ['Tokens in', num(result.input_tokens)],
    ['Tokens out', num(result.output_tokens)],
    ['Latency', ms(result.latency_ms)],
    ['LLM calls', num(llmCalls)],
    ['Steps', num(result.trace.length)],
    ['TigerGraph queries', num(tgQueries)],
  ]
  return (
    <>
      <section className="panel-x" aria-label="Answer">
        <header className="panel-x-head">
          <h3 className="panel-x-title">Answer</h3>
          <R2StatusBadge status={result.status} />
        </header>
        {shown && <MechanismBadges mechanisms={shown} />}
        {result.explanation && (
          <p className="r2-why">
            <span className="muted small">Why this status: </span>
            {whyLine(result.explanation)}
          </p>
        )}
        <AnswerBody answer={result.answer} />
        {result.explanation && (
          <>
            <h4 className="section-label">Explanation</h4>
            <p className="r2-explanation">{result.explanation}</p>
          </>
        )}
        <h4 className="section-label">Citations</h4>
        {result.citations.length ? (
          <ul className="citations" aria-label="Citations">
            {result.citations.map((id) => (
              <CitationItem key={id} id={id} />
            ))}
          </ul>
        ) : (
          <p className="muted small">No citations.</p>
        )}
        <dl className="r2-totals">
          {totals.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        {result.graph_backend === 'local' && (
          <p className="muted small">Development backend: not a TigerGraph run.</p>
        )}
      </section>
      <section className="panel-x" aria-label="Trace">
        <header className="panel-x-head">
          <div>
            <h3 className="panel-x-title">Trace</h3>
            <p className="panel-x-sub">Every model call and every TigerGraph query, in order</p>
          </div>
          <span className="muted small">{result.trace.length} steps</span>
        </header>
        <R2Trace steps={result.trace} />
      </section>
    </>
  )
}

function SubmissionPanel() {
  const [records, setRecords] = useState<R2Answer[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [selected, setSelected] = useState('')

  useEffect(() => {
    let cancelled = false
    loadRound2Submission().then(
      (list) => {
        if (cancelled) return
        setRecords(list)
        setSelected(list[0]?.qid ?? '')
      },
      (e) => {
        if (!cancelled) setLoadError(e instanceof Error ? e.message : 'Could not load the submitted answers')
      },
    )
    return () => {
      cancelled = true
    }
  }, [])

  if (loadError) return <Notice onClose={() => setLoadError(null)}>{loadError}</Notice>
  if (!records) {
    return <p className="muted r2-loading"><span className="spinner" aria-hidden="true" /> Loading the submitted answers…</p>
  }
  const chosen = records.find((r) => r.qid === selected) ?? records[0]
  return (
    <>
      <section className="panel-x">
        <p className="muted small">
          Recorded public answers from the submitted run. Nothing is run and no model is called: the traces are the
          ones the agent produced.
        </p>
        <label className="query-field">
          <span className="muted small">Submitted question </span>
          <select aria-label="Submitted question" value={chosen?.qid ?? ''} onChange={(e) => setSelected(e.target.value)}>
            {records.map((r) => (
              <option key={r.qid} value={r.qid}>{r.qid} · {STATUS_LABEL[r.status] ?? r.status}</option>
            ))}
          </select>
        </label>
      </section>
      {chosen && <R2Result result={chosen} />}
    </>
  )
}

export function Round2View() {
  const [mode, setMode] = useState<Mode>('ask')
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState<R2Answer | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [mechanisms, setMechanisms] = useState<R2Mechanisms>(R2_MECHANISM_DEFAULTS)
  const [ranWith, setRanWith] = useState<R2Mechanisms | undefined>(undefined)
  const [vector, setVector] = useState<R2VectorStatus | 'checking'>('checking')
  const [providers, setProviders] = useState<R2LlmProvider[]>([])
  const run = useRef(0)

  // Availability of the optional vector_search switch comes from the backend; until it answers, and when it
  // cannot be reached, the switch stays unavailable with a reason.
  useEffect(() => {
    let live = true
    Promise.resolve(fetchRound2Status())
      .then((s) => {
        if (!live) return
        setVector(s?.vector_search ?? { available: false, reason: 'the status could not be read' })
        setProviders(s?.llm_providers ?? [])
      })
      .catch(() => {
        if (live) setVector({ available: false, reason: 'the backend status could not be read' })
      })
    return () => {
      live = false
    }
  }, [])
  const vectorReason =
    vector === 'checking' ? 'checking availability' : vector.available ? undefined : vector.reason ?? 'not available'

  async function submit(event: FormEvent) {
    event.preventDefault()
    const q = question.trim()
    if (!q || loading) return
    const mine = ++run.current
    const asked = { ...mechanisms, vector_search: mechanisms.vector_search && !vectorReason }
    setLoading(true)
    setError(null)
    setResult(null)
    setRanWith(undefined)
    try {
      const answer = await askRound2(q, asked)
      if (mine === run.current) {
        setResult(answer)
        setRanWith(asked)
      }
    } catch (e) {
      if (mine === run.current) setError(e instanceof Error ? e.message : 'Could not reach the API')
    } finally {
      if (mine === run.current) setLoading(false)
    }
  }

  return (
    <div className="view r2-view">
      <div className="view-head">
        <div>
          <h2>Round 2 agent</h2>
          <p className="muted">Ask any question about the corpus. The agent queries TigerGraph and shows its work.</p>
          <ProviderStatusLine providers={providers} />
        </div>
      </div>

      <div className="r2-mode" role="group" aria-label="Source of answers">
        <button
          type="button"
          className={mode === 'ask' ? 'btn-primary' : ''}
          aria-pressed={mode === 'ask'}
          onClick={() => setMode('ask')}
        >
          Ask live
        </button>
        <button
          type="button"
          className={mode === 'submission' ? 'btn-primary' : ''}
          aria-pressed={mode === 'submission'}
          onClick={() => setMode('submission')}
        >
          Load from submission
        </button>
      </div>

      {mode === 'ask' && (
        <>
          <section className="panel-x">
            <form className="query-input" onSubmit={(e) => void submit(e)}>
              <div className="query-row">
                <label className="query-field">
                  <input
                    type="text"
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    placeholder="Type a question"
                    aria-label="Question"
                  />
                </label>
                <button type="submit" className="btn-primary" disabled={loading || !question.trim()}>
                  {loading ? 'Working…' : 'Ask'}
                </button>
              </div>
              <MechanismSwitches
                value={mechanisms}
                onChange={setMechanisms}
                disabled={loading}
                unavailable={vectorReason ? { vector_search: vectorReason } : undefined}
              />
            </form>
          </section>

          <p className="sr-only" role="status" aria-live="polite">
            {loading ? 'The agent is working.' : result ? `Answer ready: ${STATUS_LABEL[result.status]}.` : ''}
          </p>

          {loading && (
            <p className="muted r2-loading">
              <span className="spinner" aria-hidden="true" /> The agent is querying the graph. This can take a
              little while.
            </p>
          )}
          {error && <Notice onClose={() => setError(null)}>{error}</Notice>}
          {result && <R2Result result={result} mechanisms={ranWith} />}
        </>
      )}

      {mode === 'submission' && <SubmissionPanel />}
    </div>
  )
}
