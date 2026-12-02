import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Notice } from './components/Notice'
import { ms, num } from './format'
import { describeError, replayCommands, stageHint, whyLine } from './r2Format'
import { R2_EXAMPLES } from './r2Examples'
import { isDefaultMechanisms, R2_MECHANISM_DEFAULTS } from './r2Mechanisms'
import {
  askRound2,
  fetchRound2Doc,
  fetchRound2Status,
  loadRound2HiddenSubmission,
  loadRound2Submission,
  type R2Doc,
  type R2Progress,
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

const STATUS_ORDER: R2Status[] = ['answered', 'partial', 'not_in_corpus']

/** What each of the three statuses promises. "Unknown" is never "negative": not_in_corpus and partial say what the
 *  corpus does not contain; they never assert that something did not happen. */
const STATUS_MEANING: Record<R2Status, string> = {
  answered: 'The corpus fully supports the answer, and every claim is cited.',
  partial: 'Only some parts of the question are in the corpus. The answer says which parts, and cites those.',
  not_in_corpus: 'Nothing in the corpus answers it. The agent says so instead of guessing; this is "unknown", not "no".',
}

export function StatusLegend() {
  return (
    <ul className="r2-legend" aria-label="The three statuses">
      {STATUS_ORDER.map((st) => (
        <li key={st}>
          <span className={`r2-status r2-status-${st}`}>{st}</span>
          <span className="muted small">{STATUS_MEANING[st]}</span>
        </li>
      ))}
    </ul>
  )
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

const NOTE_FLAG = /probe|hygiene|fail(ed)? over|failover|fallback|retry|retried|repeated|skipp|empty/i

/** The trace as a timeline: LLM steps (tokens, provider and model), TigerGraph steps (query, params, rows, ms), and
 *  the probe / hygiene / failover notes the agent recorded. `live` marks a trace that is still growing. */
export function R2Trace({ steps, live }: { steps: R2TraceStep[]; live?: boolean }) {
  return (
    <ol className={live ? 'r2-trace r2-trace-live' : 'r2-trace'} aria-label="Agent trace">
      {steps.map((s, idx) => {
        const tokens = (s.input_tokens ?? 0) + (s.output_tokens ?? 0)
        const hasTokens = s.input_tokens !== undefined || s.output_tokens !== undefined
        return (
          <li
            key={s.step}
            className={`${s.tigergraph ? 'r2-step r2-step-tg' : 'r2-step'}${live && idx === steps.length - 1 ? ' r2-step-new' : ''}`}
          >
            <span className="step-n">{s.step}</span>
            <div className="r2-step-body">
              <div className="r2-step-head">
                <code className="tool">{s.tool}</code>
                <span className={s.tigergraph ? 'tag tag-gain' : 'tag'}>
                  {s.tigergraph ? 'TigerGraph: yes' : 'TigerGraph: no'}
                </span>
                {!s.tigergraph && s.provider && (
                  <span className="tag" title={s.model ?? undefined}>
                    {s.provider}
                    {s.model ? ` · ${s.model}` : ''}
                  </span>
                )}
                {s.cache === 'hit' && <span className="tag" title="Recorded model response replayed">replayed</span>}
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
              {s.note && <p className={NOTE_FLAG.test(s.note) ? 'step-notes r2-note-flag' : 'step-notes'}>{s.note}</p>}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

/** One strip of figures for a finished answer: tokens, LLM steps, TigerGraph calls, latency, provider and model. */
export function R2Metrics({ result }: { result: R2Answer }) {
  const llm = result.trace.filter((s) => !s.tigergraph)
  const llmCalls = llm.filter((s) => s.input_tokens !== undefined || s.output_tokens !== undefined).length
  const tgQueries = result.trace.filter((s) => s.tigergraph).length
  const served = [...new Set(llm.filter((s) => s.provider || s.model).map((s) => [s.provider, s.model].filter(Boolean).join(' · ')))]
  const totals: [string, string][] = [
    ['Tokens in', num(result.input_tokens)],
    ['Tokens out', num(result.output_tokens)],
    ['Latency', ms(result.latency_ms)],
    ['LLM calls', num(llmCalls)],
    ['Steps', num(result.trace.length)],
    ['TigerGraph queries', num(tgQueries)],
  ]
  return (
    <dl className="r2-totals" aria-label="Run metrics">
      {totals.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
      {served.length > 0 && (
        <div className="r2-served">
          <dt>Provider · model</dt>
          <dd>{served.join(', ')}</dd>
        </div>
      )}
    </dl>
  )
}

export function R2Result({ result, mechanisms, heading }: { result: R2Answer; mechanisms?: R2Mechanisms; heading?: string }) {
  // The switches the answer itself reports win; the form's choice is only a fallback for older records.
  const shown = result.mechanisms ?? mechanisms
  const [raw, setRaw] = useState(false)
  return (
    <>
      <section className="panel-x r2-answer-card" aria-label="Answer">
        <header className="panel-x-head">
          <div>
            <h3 className="panel-x-title">Answer</h3>
            {heading && <p className="panel-x-sub">{heading}</p>}
          </div>
          <R2StatusBadge status={result.status} />
        </header>
        <p className="muted small r2-status-meaning">{STATUS_MEANING[result.status] ?? ''}</p>
        {shown && <MechanismBadges mechanisms={shown} />}
        {result.explanation && (
          <p className="r2-why">
            <span className="muted small">Why this status: </span>
            {whyLine(result.explanation)}
          </p>
        )}
        <div className="r2-answer-tools">
          <button type="button" className="link small" aria-pressed={raw} onClick={() => setRaw((v) => !v)}>
            {raw ? 'Show formatted' : 'Show raw'}
          </button>
        </div>
        {raw ? (
          <pre className="r2-pre" aria-label="Raw answer">{JSON.stringify(result.answer, null, 2)}</pre>
        ) : (
          <AnswerBody answer={result.answer} />
        )}
        {result.explanation && (
          <>
            <h4 className="section-label">Explanation</h4>
            <p className="r2-explanation">{result.explanation}</p>
          </>
        )}
        <h4 className="section-label">Citations</h4>
        {result.citations.length ? (
          <ul className="citations r2-chips" aria-label="Citations">
            {result.citations.map((id) => (
              <CitationItem key={id} id={id} />
            ))}
          </ul>
        ) : (
          <p className="muted small">No citations.</p>
        )}
        <R2Metrics result={result} />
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

/** The in-progress state: spinner, a progress bar, elapsed seconds, a stage hint, and the trace as it grows. */
export function R2Loader({ progress }: { progress: R2Progress | null }) {
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    const started = Date.now()
    const timer = setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 500)
    return () => clearInterval(timer)
  }, [])
  const steps = progress?.steps ?? []
  const tg = steps.filter((s) => s.tigergraph).length
  return (
    <section className="panel-x r2-loader" aria-label="In progress">
      <div className="r2-loader-head">
        <span className="spinner" aria-hidden="true" />
        <strong>The agent is querying the graph.</strong>
        <span className="r2-elapsed" aria-label="Seconds elapsed">{elapsed} s</span>
      </div>
      <div className="r2-progress" role="progressbar" aria-label="The agent is working" aria-busy="true">
        <span />
      </div>
      <p className="muted small r2-stage">{stageHint(steps)}</p>
      <p className="muted small">
        {steps.length} {steps.length === 1 ? 'step' : 'steps'} so far, {tg} TigerGraph {tg === 1 ? 'query' : 'queries'}.
        A question usually takes 10 to 40 seconds; a TigerGraph workspace that has been idle needs longer.
      </p>
      {steps.length > 0 && <R2Trace steps={steps} live />}
    </section>
  )
}

function isPublicQid(qid: string): boolean {
  return /^r2-pub-\d+$/.test(qid)
}

const PUBLIC_TEXT: Record<string, string> = Object.fromEntries(
  R2_EXAMPLES.flatMap((g) => g.questions.map((q) => [q.qid, q.text] as const)),
)

export function SubmissionPanel() {
  const [set, setSet] = useState<'public' | 'hidden'>('public')
  const [records, setRecords] = useState<R2Answer[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [selected, setSelected] = useState('')

  useEffect(() => {
    let cancelled = false
    setRecords(null)
    setLoadError(null)
    const load = set === 'hidden' ? loadRound2HiddenSubmission : loadRound2Submission
    load().then(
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
  }, [set])

  const chosen = records?.find((r) => r.qid === selected) ?? records?.[0]
  const counts = useMemo(() => {
    const c: Record<string, number> = {}
    for (const r of records ?? []) c[r.status] = (c[r.status] ?? 0) + 1
    return c
  }, [records])
  return (
    <>
      <section className="panel-x r2-repro">
        <header className="panel-x-head">
          <div>
            <h3 className="panel-x-title">Submitted answers</h3>
            <p className="panel-x-sub">
              Browse the answers and traces we submitted for the public and hidden sets, and copy the command that
              replays one exactly.
            </p>
          </div>
        </header>
        <div className="r2-repro-controls">
          <div className="r2-mode" role="group" aria-label="Submitted set">
            <button type="button" className={set === 'public' ? 'r2-tab r2-tab-active' : 'r2-tab'} aria-pressed={set === 'public'} onClick={() => setSet('public')}>
              Public set
            </button>
            <button type="button" className={set === 'hidden' ? 'r2-tab r2-tab-active' : 'r2-tab'} aria-pressed={set === 'hidden'} onClick={() => setSet('hidden')}>
              Hidden set
            </button>
          </div>
          {records && (
            <label className="query-field">
              <span className="muted small">Question id </span>
              <select aria-label="Submitted question" value={chosen?.qid ?? ''} onChange={(e) => setSelected(e.target.value)}>
                {records.map((r) => (
                  <option key={r.qid} value={r.qid}>{r.qid} · {STATUS_LABEL[r.status] ?? r.status}</option>
                ))}
              </select>
            </label>
          )}
          {records && (
            <span className="muted small">
              {records.length} answers: {STATUS_ORDER.map((st) => `${counts[st] ?? 0} ${st}`).join(', ')}
            </span>
          )}
        </div>
        {set === 'hidden' && (
          <p className="muted small">
            The hidden questions are not shown here. The submitted answers and traces are the shipped file.
          </p>
        )}
        {chosen && isPublicQid(chosen.qid) && PUBLIC_TEXT[chosen.qid] && (
          <p className="r2-qtext"><span className="muted small">Question: </span>{PUBLIC_TEXT[chosen.qid]}</p>
        )}
        {chosen && (
          <details className="r2-cli">
            <summary>Replay command (command line)</summary>
            <p className="muted small">
              Run from the repository root with TigerGraph running and <code>.env</code> filled in. A live run can word
              the answer differently; a replay re-uses the recorded model responses (TigerGraph is still queried live),
              it is not a new model run.
            </p>
            <pre className="r2-pre" aria-label="Replay command">{replayCommands(set, chosen.qid)}</pre>
          </details>
        )}
      </section>
      {loadError && <Notice onClose={() => setLoadError(null)}>{loadError}</Notice>}
      {!records && !loadError && (
        <p className="muted r2-loading"><span className="spinner" aria-hidden="true" /> Loading the submitted answers…</p>
      )}
      {chosen && <R2Result result={chosen} heading={`Submitted answer for ${chosen.qid}`} />}
    </>
  )
}

const ABOUT_KEY = 'ogr-r2-about'

function readAbout(): boolean {
  try {
    return localStorage.getItem(ABOUT_KEY) === 'open'
  } catch {
    return false // blocked site data: the default, collapsed
  }
}

/** What the agent does, in one paragraph, collapsed by default (the state is remembered in this browser). */
export function AboutAgent() {
  const [open, setOpen] = useState(readAbout)
  return (
    <details
      className="r2-about"
      open={open}
      onToggle={(e) => {
        const next = (e.currentTarget as HTMLDetailsElement).open
        setOpen(next)
        try {
          localStorage.setItem(ABOUT_KEY, next ? 'open' : 'closed')
        } catch {
          // remembered for this page load only
        }
      }}
    >
      <summary>About this agent</summary>
      <p>
        One agent answers questions about a corpus of Wikipedia-style articles. It plans, calls TigerGraph queries,
        reads what comes back and answers with citations. Every answer shows the exact chain it used.
      </p>
    </details>
  )
}

function ExampleQuestions({
  onPick,
  disabled,
  open,
  onToggle,
}: {
  onPick: (text: string) => void
  disabled: boolean
  open: boolean
  onToggle: (open: boolean) => void
}) {
  return (
    <details
      className="r2-examples"
      aria-label="Example questions"
      open={open}
      onToggle={(e) => onToggle((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary>Example questions (from the public question set)</summary>
      <div className="r2-example-groups">
        {R2_EXAMPLES.map((g) => (
          <div key={g.title} className="r2-example-group">
            <span className="r2-example-title" title={g.hint}>{g.title}</span>
            {g.questions.map((q) => (
              <button
                key={q.qid}
                type="button"
                className="r2-example"
                disabled={disabled}
                onClick={() => onPick(q.text)}
              >
                {q.text}
              </button>
            ))}
          </div>
        ))}
      </div>
    </details>
  )
}

const WIDE_QUERY = '(min-width: 1100px)'

/** True on screens wide enough for the side column; true when matchMedia is unavailable (tests, old browsers). */
function useWide(): boolean {
  const supported = typeof window !== 'undefined' && typeof window.matchMedia === 'function'
  const [wide, setWide] = useState(() => (supported ? window.matchMedia(WIDE_QUERY).matches : true))
  useEffect(() => {
    if (!supported) return
    const mq = window.matchMedia(WIDE_QUERY)
    const on = () => setWide(mq.matches)
    mq.addEventListener?.('change', on)
    return () => mq.removeEventListener?.('change', on)
  }, [supported])
  return wide
}

/** The mechanism switches. On wide screens they sit open in the side column; on narrow ones they are a one-line
 *  "Options (n on)" disclosure right under the question box. One element, placed by CSS. */
function Options({
  value,
  onChange,
  disabled,
  unavailable,
}: {
  value: R2Mechanisms
  onChange: (next: R2Mechanisms) => void
  disabled: boolean
  unavailable?: Partial<Record<R2MechanismName, string>>
}) {
  const wide = useWide()
  const [open, setOpen] = useState(false)
  const on = (Object.keys(value) as R2MechanismName[]).filter((n) => value[n] && !unavailable?.[n]).length
  return (
    <details
      className="r2-options"
      open={wide || open}
      onToggle={(e) => {
        if (!wide) setOpen((e.currentTarget as HTMLDetailsElement).open)
      }}
    >
      <summary>Options ({on} on)</summary>
      <MechanismSwitches value={value} onChange={onChange} disabled={disabled} unavailable={unavailable} />
    </details>
  )
}

export function Round2View() {
  const [mode, setMode] = useState<Mode>('ask')
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState<R2Answer | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [progress, setProgress] = useState<R2Progress | null>(null)
  const [mechanisms, setMechanisms] = useState<R2Mechanisms>(R2_MECHANISM_DEFAULTS)
  const [ranWith, setRanWith] = useState<R2Mechanisms | undefined>(undefined)
  const [vector, setVector] = useState<R2VectorStatus | 'checking'>('checking')
  const [providers, setProviders] = useState<R2LlmProvider[]>([])
  const wide = useWide()
  // examples open at first on wide screens; closed on phones so the Options line is right under the question box
  const [examplesOpen, setExamplesOpen] = useState(wide)
  const run = useRef(0)

  // Availability of the optional vector_search switch comes from the backend and never blocks the page: until
  // it answers (the backend may still be checking), and when it cannot be reached, only that switch stays
  // greyed out with its reason. Everything else works without the embedding service.
  useEffect(() => {
    let live = true
    let timer: ReturnType<typeof setTimeout> | undefined
    let tries = 0
    const check = () => {
      Promise.resolve(fetchRound2Status())
        .then((s) => {
          if (!live) return
          setVector(s?.vector_search ?? { available: false, reason: 'the status could not be read' })
          setProviders(s?.llm_providers ?? [])
          if (s?.checking && ++tries < 6) timer = setTimeout(check, 2000) // the backend's check was still running
        })
        .catch(() => {
          if (live) setVector({ available: false, reason: 'the backend status could not be read' })
        })
    }
    check()
    return () => {
      live = false
      if (timer) clearTimeout(timer)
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
    setExamplesOpen(false) // keep the progress and the answer in view, not the list of examples
    setError(null)
    setResult(null)
    setProgress(null)
    setRanWith(undefined)
    try {
      const answer = await askRound2(q, asked, (p) => {
        if (mine === run.current) setProgress(p)
      })
      if (mine === run.current) {
        setResult(answer)
        setRanWith(asked)
      }
    } catch (e) {
      if (mine === run.current) setError(describeError(e))
    } finally {
      if (mine === run.current) {
        setLoading(false)
        setProgress(null)
      }
    }
  }

  const tabHelp: Record<Mode, string> = {
    ask: 'Runs the agent now against TigerGraph with a live model call.',
    submission: 'Recorded results: nothing is run and no model is called.',
  }

  const form = (
    <section className="panel-x r2-input">
      <form className="query-input" onSubmit={(e) => void submit(e)}>
        <div className="query-row">
          <label className="query-field">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Type a question, or pick an example below"
              aria-label="Question"
            />
          </label>
          <button type="submit" className="btn-primary" disabled={loading || !question.trim()}>
            {loading ? 'Working…' : 'Ask'}
          </button>
        </div>
        <ExampleQuestions onPick={setQuestion} disabled={loading} open={examplesOpen} onToggle={setExamplesOpen} />
      </form>
    </section>
  )

  return (
    <div className="view r2-view">
      <div className="r2-mode" role="group" aria-label="Source of answers">
        <button
          type="button"
          className={mode === 'ask' ? 'r2-tab r2-tab-active' : 'r2-tab'}
          aria-pressed={mode === 'ask'}
          onClick={() => setMode('ask')}
        >
          Ask a question
        </button>
        <button
          type="button"
          className={mode === 'submission' ? 'r2-tab r2-tab-active' : 'r2-tab'}
          aria-pressed={mode === 'submission'}
          onClick={() => setMode('submission')}
        >
          Submitted answers
        </button>
      </div>
      <p className="muted small r2-tab-help">{tabHelp[mode]}</p>

      <div className={`r2-layout r2-layout-${mode}`}>
        {mode === 'ask' && form}

        <aside className="r2-side" aria-label="About, statuses and settings">
          {mode === 'ask' && (
            <Options
              value={mechanisms}
              onChange={setMechanisms}
              disabled={loading}
              unavailable={vectorReason ? { vector_search: vectorReason } : undefined}
            />
          )}
          <div className="r2-info">
            <AboutAgent />
            <h4 className="section-label">The three statuses</h4>
            <StatusLegend />
            <ProviderStatusLine providers={providers} />
          </div>
        </aside>

        <div className="r2-out">
          {mode === 'ask' && (
            <>
              <p className="sr-only" role="status" aria-live="polite">
                {loading ? 'The agent is working.' : result ? `Answer ready: ${STATUS_LABEL[result.status]}.` : ''}
              </p>
              {loading && <R2Loader progress={progress} />}
              {error && <Notice onClose={() => setError(null)}>{error}</Notice>}
              {result && <R2Result result={result} mechanisms={ranWith} />}
            </>
          )}
          {mode === 'submission' && <SubmissionPanel />}
        </div>
      </div>
    </div>
  )
}
