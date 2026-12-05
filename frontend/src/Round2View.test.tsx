import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { Round2View } from './Round2View'
import { whyLine } from './r2Format'
import { ApiError } from './services/http'
import * as r2Service from './services/r2Service'
import type { R2Answer } from './types'

vi.mock('./services/r2Service')
const mocked = vi.mocked(r2Service)

function record(over: Partial<R2Answer> = {}): R2Answer {
  return {
    qid: 'live-1',
    status: 'answered',
    answer: 'Ann Alpha',
    explanation: 'Won both finals.',
    citations: ['E1', 'E2'],
    input_tokens: 300,
    output_tokens: 30,
    latency_ms: 1500,
    graph_backend: 'tigergraph',
    trace: [
      { step: 1, tool: 'plan', tigergraph: false, input_tokens: 100, output_tokens: 10, ms: 400, note: 'thinking' },
      { step: 2, tool: 'find_events', tigergraph: true, query: 'r2_find_events', params: { sport: 'X' }, rows: 7, ms: 55 },
      { step: 3, tool: 'llm_step', tigergraph: false, input_tokens: 200, output_tokens: 20, ms: 900 },
    ],
    ...over,
  }
}

async function ask(result: R2Answer | Error) {
  if (result instanceof Error) mocked.askRound2.mockRejectedValue(result)
  else mocked.askRound2.mockResolvedValue(result)
  render(
    <MemoryRouter>
      <Round2View />
    </MemoryRouter>,
  )
  fireEvent.change(screen.getByLabelText('Question'), { target: { value: 'anything' } })
  fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
}

beforeEach(() => vi.resetAllMocks())

describe('Round2View', () => {
  it.each([
    ['answered', 'Answered'],
    ['partial', 'Partial'],
    ['not_in_corpus', 'Not in corpus'],
  ] as const)('renders the %s status', async (status, label) => {
    await ask(record({ status, answer: status === 'not_in_corpus' ? null : 'x' }))
    const badge = await screen.findByText(label)
    expect(badge.closest('.r2-status')).toHaveClass(`r2-status-${status}`)
    if (status === 'not_in_corpus') expect(screen.getByText('No answer returned.')).toBeInTheDocument()
  })

  it('shows loading while the agent works', async () => {
    mocked.askRound2.mockReturnValue(new Promise(() => undefined))
    render(
      <MemoryRouter>
        <Round2View />
      </MemoryRouter>,
    )
    fireEvent.change(screen.getByLabelText('Question'), { target: { value: 'q' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText(/querying the graph/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Working…' })).toBeDisabled()
  })

  it('renders a list of objects as a table', async () => {
    await ask(record({ answer: [{ nation: 'USA', golds: 3 }, { nation: 'KEN', golds: 2 }] }))
    const table = await screen.findByRole('table')
    expect(within(table).getByRole('columnheader', { name: 'nation' })).toBeInTheDocument()
    expect(within(table).getAllByRole('row')).toHaveLength(3)
    expect(within(table).getByText('KEN')).toBeInTheDocument()
  })

  it('renders other JSON as formatted pre and shows citations and totals', async () => {
    await ask(record({ answer: { winner: 'Ann' } }))
    const pre = await screen.findByText(/"winner": "Ann"/)
    expect(pre.tagName).toBe('PRE')
    const cites = within(screen.getByRole('list', { name: 'Citations' }))
    expect(cites.getByText('E1')).toBeInTheDocument()
    expect(cites.getByText('E2')).toBeInTheDocument()
    expect(screen.getByText('LLM calls').nextSibling).toHaveTextContent('2')
    expect(screen.getByText('TigerGraph queries').nextSibling).toHaveTextContent('1')
    expect(screen.getByText('Tokens in').nextSibling).toHaveTextContent('300')
  })

  it('renders the trace in order with TigerGraph tags', async () => {
    await ask(record())
    const steps = within(await screen.findByRole('list', { name: 'Agent trace' })).getAllByRole('listitem')
    expect(steps).toHaveLength(3)
    expect(within(steps[0]).getByText('TigerGraph: no')).toBeInTheDocument()
    expect(within(steps[1]).getByText('TigerGraph: yes')).toBeInTheDocument()
    expect(within(steps[1]).getByText('r2_find_events')).toBeInTheDocument()
    expect(within(steps[1]).getByText('{"sport":"X"}')).toBeInTheDocument()
    expect(within(steps[1]).getByText('7 rows')).toBeInTheDocument()
    expect(within(steps[1]).getByText('55 ms')).toBeInTheDocument()
    expect(within(steps[0]).getByText('thinking')).toBeInTheDocument()
    expect(within(steps[0]).getByText('110 tokens')).toBeInTheDocument()
  })

  it('shows an error and no answer when the call fails', async () => {
    await ask(new ApiError('TigerGraph could not be reached', 503))
    expect(await screen.findByRole('alert')).toHaveTextContent('TigerGraph could not be reached')
    await waitFor(() => expect(screen.queryByLabelText('Answer')).toBeNull())
    expect(screen.getByRole('button', { name: 'Ask' })).toBeEnabled()
  })

  it('shows the first sentence of the explanation as the reason for the status', async () => {
    await ask(record({ explanation: 'Used repeat_winners with judo. It returned 6 rows, all shown.' }))
    const why = await screen.findByText('Why this status:')
    expect(why.parentElement).toHaveTextContent('Used repeat_winners with judo.')
    expect(why.parentElement).not.toHaveTextContent('It returned 6 rows')
  })

  it('caps a very long first sentence in the reason line', () => {
    const long = 'a'.repeat(400)
    const line = whyLine(`${long}. Second.`)
    expect(line.endsWith('…')).toBe(true)
    expect(line.length).toBeLessThanOrEqual(218)
    expect(whyLine('   ')).toBe('')
  })

  it('expands a citation into its corpus excerpt and source link', async () => {
    mocked.fetchRound2Doc.mockResolvedValue({
      doc_id: 'E1',
      title: 'Men’s 100 metres',
      url: 'https://en.wikipedia.org/wiki/Example',
      excerpt: 'The final was held on 3 August.',
    })
    await ask(record())
    const toggle = await screen.findByRole('button', { name: /E1/ })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)
    expect(await screen.findByText('The final was held on 3 August.')).toBeInTheDocument()
    expect(screen.getByText('Men’s 100 metres')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Source page' })).toHaveAttribute(
      'href',
      'https://en.wikipedia.org/wiki/Example',
    )
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(mocked.fetchRound2Doc).toHaveBeenCalledWith('E1')
  })

  it('shows the reason when a citation cannot be loaded', async () => {
    mocked.fetchRound2Doc.mockRejectedValue(new ApiError('No corpus document has that id', 404))
    await ask(record())
    fireEvent.click(await screen.findByRole('button', { name: /E2/ }))
    expect(await screen.findByText('No corpus document has that id')).toBeInTheDocument()
  })

  it('serves the submitted public answers without asking the agent', async () => {
    mocked.loadRound2Submission.mockResolvedValue([
      record({ qid: 'r2-pub-001' }),
      record({ qid: 'r2-pub-002', status: 'partial', answer: 'Part only' }),
    ])
    render(
      <MemoryRouter>
        <Round2View />
      </MemoryRouter>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Submitted answers' }))
    const select = await screen.findByRole('combobox', { name: 'Submitted question' })
    expect(within(select).getAllByRole('option')).toHaveLength(2)
    expect(await screen.findByText('Ann Alpha')).toBeInTheDocument()
    fireEvent.change(select, { target: { value: 'r2-pub-002' } })
    expect(await screen.findByText('Part only')).toBeInTheDocument()
    expect(screen.getByText('Partial').closest('.r2-status')).toHaveClass('r2-status-partial')
    expect(mocked.askRound2).not.toHaveBeenCalled()
  })

  it('shows an error when the submitted answers cannot be loaded', async () => {
    mocked.loadRound2Submission.mockRejectedValue(new ApiError('The public answers are not in this checkout', 404))
    render(
      <MemoryRouter>
        <Round2View />
      </MemoryRouter>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Submitted answers' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The public answers are not in this checkout')
  })
})

describe('Round2View mechanism switches', () => {
  function mount() {
    render(
      <MemoryRouter>
        <Round2View />
      </MemoryRouter>,
    )
    fireEvent.change(screen.getByLabelText('Question'), { target: { value: 'q' } })
  }

  it('starts with the submitted defaults: probe and hygiene on, graph off', () => {
    mount()
    expect(screen.getByRole('checkbox', { name: 'Empty-result probe + loop hygiene' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Graph traversal off (text search only, ablation)' })).not.toBeChecked()
  })

  it('sends the defaults when nothing is changed', async () => {
    mocked.askRound2.mockResolvedValue(record())
    mount()
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
    await screen.findByText('Answer')
    expect(mocked.askRound2).toHaveBeenCalledWith('q', { probe_hygiene: true, graph_off: false, vector_search: false }, expect.any(Function))
    expect(screen.queryByText(/Non-default settings/)).not.toBeInTheDocument()
  })

  it('sends graph off and labels the result as non-default', async () => {
    mocked.askRound2.mockResolvedValue(record())
    mount()
    fireEvent.click(screen.getByRole('checkbox', { name: 'Graph traversal off (text search only, ablation)' }))
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText(/Non-default settings, live model call, not the submitted configuration/))
      .toBeInTheDocument()
    expect(mocked.askRound2).toHaveBeenCalledWith('q', { probe_hygiene: true, graph_off: true, vector_search: false }, expect.any(Function))
    expect(screen.getByText('Graph traversal off (text search only, ablation): on')).toBeInTheDocument()
  })

  it('has a third switch, vector search, unchecked by default', async () => {
    mocked.fetchRound2Status.mockResolvedValue({ schema_installed: true, vector_search: { available: true, reason: null } })
    mount()
    const box = await screen.findByRole('checkbox', {
      name: 'Vector search (TigerGraph vector index; needs embedding service)',
    })
    await waitFor(() => expect(box).toBeEnabled())
    expect(box).not.toBeChecked()
  })

  it('greys vector search out with the reason when it is unavailable, and never sends it on', async () => {
    mocked.fetchRound2Status.mockResolvedValue({
      schema_installed: true,
      vector_search: { available: false, reason: 'the embedding service did not answer (OSError)' },
    })
    mocked.askRound2.mockResolvedValue(record())
    mount()
    const box = screen.getByRole('checkbox', { name: /Vector search/ })
    expect(await screen.findByText(/unavailable: the embedding service did not answer/)).toBeInTheDocument()
    expect(box).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
    await screen.findByText('Answer')
    expect(mocked.askRound2).toHaveBeenCalledWith('q', { probe_hygiene: true, graph_off: false, vector_search: false }, expect.any(Function))
  })

  it('is unavailable when the status cannot be read', async () => {
    mocked.fetchRound2Status.mockRejectedValue(new Error('down'))
    mount()
    expect(await screen.findByText(/unavailable: the backend status could not be read/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /Vector search/ })).toBeDisabled()
  })

  it('sends vector search on and labels the result as non-default when it is available', async () => {
    mocked.fetchRound2Status.mockResolvedValue({ schema_installed: true, vector_search: { available: true, reason: null } })
    mocked.askRound2.mockResolvedValue(record({ mechanisms: { probe_hygiene: true, graph_off: false, vector_search: true } }))
    mount()
    const box = await screen.findByRole('checkbox', { name: /Vector search/ })
    await waitFor(() => expect(box).toBeEnabled())
    fireEvent.click(box)
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText(/Non-default settings, live model call, not the submitted configuration/))
      .toBeInTheDocument()
    expect(mocked.askRound2).toHaveBeenCalledWith('q', { probe_hygiene: true, graph_off: false, vector_search: true }, expect.any(Function))
    expect(screen.getByText('Vector search (TigerGraph vector index; needs embedding service): on')).toBeInTheDocument()
  })

  it('shows the LLM provider status and flags a failing provider', async () => {
    mocked.fetchRound2Status.mockResolvedValue({
      schema_installed: true,
      vector_search: { available: false, reason: 'x' },
      llm_providers: [
        { name: 'primary', model: 'm1', healthy: false, last_checked: 't', reason: 'HTTP 502' },
        { name: 'other', model: 'm2', healthy: true, last_checked: 't', reason: null },
        { name: 'third', model: 'm3', healthy: null, last_checked: null, reason: 'not checked yet' },
      ],
    })
    mount()
    const failing = await screen.findByText('primary: down (HTTP 502)')
    expect(failing).toHaveClass('tag-warn')
    expect(screen.getByText('other: ok')).not.toHaveClass('tag-warn')
    expect(screen.getByText('third: not checked')).not.toHaveClass('tag-warn')
  })

  it('shows no provider line when the status has none', async () => {
    mocked.fetchRound2Status.mockResolvedValue({ schema_installed: true, vector_search: { available: false, reason: 'x' } })
    mount()
    await screen.findByText(/unavailable: x/)
    expect(screen.queryByLabelText('LLM provider status')).not.toBeInTheDocument()
  })

  it('shows the steps total in the answer', async () => {
    await ask(record())
    expect(await screen.findByText('Steps')).toBeInTheDocument()
  })
})

describe('Round2View reported switches', () => {
  it('shows the switches the answer reports, labelled non-default when they differ', async () => {
    await ask(record({ mechanisms: { probe_hygiene: true, graph_off: true, vector_search: false } }))
    expect(await screen.findByText('Graph traversal off (text search only, ablation): on')).toBeInTheDocument()
    expect(screen.getByText(/Non-default settings, live model call/)).toBeInTheDocument()
  })

  it('does not flag an older answer that has no vector_search entry', async () => {
    await ask(record({ mechanisms: { probe_hygiene: true, graph_off: false } as never }))
    expect(await screen.findByText('Graph traversal off (text search only, ablation): off')).toBeInTheDocument()
    expect(screen.queryByText(/Non-default settings/)).not.toBeInTheDocument()
  })

  it('shows no non-default label for the defaults', async () => {
    await ask(record({ mechanisms: { probe_hygiene: true, graph_off: false, vector_search: false } }))
    expect(await screen.findByText('Graph traversal off (text search only, ablation): off')).toBeInTheDocument()
    expect(screen.queryByText(/Non-default settings/)).not.toBeInTheDocument()
  })
})

describe('Round2View for judges', () => {
  function mountView() {
    return render(
      <MemoryRouter>
        <Round2View />
      </MemoryRouter>,
    )
  }

  it('explains the three statuses and offers public example questions that only fill the box', () => {
    mountView()
    const legend = within(screen.getByRole('list', { name: 'The three statuses' }))
    expect(legend.getByText('answered')).toBeInTheDocument()
    expect(legend.getByText('partial')).toBeInTheDocument()
    expect(legend.getByText('not_in_corpus')).toBeInTheDocument()
    const examples = within(screen.getByLabelText('Example questions'))
    for (const kind of ['Count and compare', 'Multi-hop', 'Temporal changes', 'Conflicting sources']) {
      expect(examples.getByText(kind)).toBeInTheDocument()
    }
    expect(examples.getByText('Partly or not in the corpus')).toBeInTheDocument()
    fireEvent.click(examples.getByRole('button', { name: /Cocoon/ }))
    expect(screen.getByLabelText('Question')).toHaveValue('What was the box-office gross of the 1985 film Cocoon?')
    expect(mocked.askRound2).not.toHaveBeenCalled()
  })

  it('shows an obvious in-progress state: spinner, elapsed seconds, stage hint, live steps, Ask disabled', async () => {
    let report: (p: r2Service.R2Progress) => void = () => undefined
    mocked.askRound2.mockImplementation((_q, _m, onProgress) => {
      report = onProgress ?? report
      return new Promise(() => undefined)
    })
    mountView()
    fireEvent.change(screen.getByLabelText('Question'), { target: { value: 'q' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByRole('progressbar')).toBeInTheDocument()
    expect(screen.getByLabelText('Seconds elapsed')).toHaveTextContent('0 s')
    expect(screen.getByText(/planning which TigerGraph queries/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Working…' })).toBeDisabled()
    act(() =>
      report({
        elapsedS: 3,
        steps: [{ step: 1, tool: 'find_events', tigergraph: true, query: 'r2_find_events', rows: 7, ms: 55 }],
      }),
    )
    expect(await screen.findByText(/Read 7 rows with r2_find_events/)).toBeInTheDocument()
    expect(screen.getByText(/1 step so far, 1 TigerGraph query/)).toBeInTheDocument()
    expect(within(screen.getByRole('list', { name: 'Agent trace' })).getAllByRole('listitem')).toHaveLength(1)
  })

  it('says plainly that TigerGraph is paused when it answers with non-JSON', async () => {
    await ask(new ApiError('TigerGraph returned non-JSON; is the workspace paused?', 503))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('TigerGraph is paused or unreachable')
    expect(alert).toHaveTextContent('Resume the TigerGraph workspace')
  })

  it('toggles between the formatted and the raw answer', async () => {
    await ask(record({ answer: { winner: 'Ann' } }))
    fireEvent.click(await screen.findByRole('button', { name: 'Show raw' }))
    expect(screen.getByLabelText('Raw answer')).toHaveTextContent('"winner": "Ann"')
    fireEvent.click(screen.getByRole('button', { name: 'Show formatted' }))
    expect(screen.queryByLabelText('Raw answer')).toBeNull()
  })

  it('describes what the status means and shows provider and model in the metrics strip', async () => {
    await ask(
      record({
        status: 'partial',
        trace: [{ step: 1, tool: 'plan', tigergraph: false, input_tokens: 1, output_tokens: 1, ms: 5, provider: 'primary', model: 'm-1' }],
      }),
    )
    expect(await screen.findByText(/Only some parts of the question are in the corpus/)).toBeInTheDocument()
    expect(screen.getByLabelText('Run metrics')).toHaveTextContent('primary · m-1')
  })

  it('flags probe, hygiene and failover notes in the trace', async () => {
    await ask(
      record({
        trace: [
          { step: 1, tool: 'x', tigergraph: true, query: 'q', rows: 0, ms: 1, note: 'empty-result probe ran: name index' },
          { step: 2, tool: 'y', tigergraph: false, input_tokens: 1, output_tokens: 1, ms: 1, note: 'plain note' },
        ],
      }),
    )
    expect(await screen.findByText('empty-result probe ran: name index')).toHaveClass('r2-note-flag')
    expect(screen.getByText('plain note')).not.toHaveClass('r2-note-flag')
  })

  it('stays usable without the embedding host: only vector search is greyed out, with its reason', async () => {
    mocked.fetchRound2Status.mockResolvedValue({
      checking: false,
      schema_installed: true,
      vector_search: { available: false, reason: 'EMBEDDING_HOST_URL is not set' },
    })
    mocked.askRound2.mockResolvedValue(record())
    mountView()
    expect(await screen.findByText(/unavailable: EMBEDDING_HOST_URL is not set/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /Vector search/ })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: 'Empty-result probe + loop hygiene' })).toBeEnabled()
    expect(screen.getByRole('checkbox', { name: /Graph traversal off/ })).toBeEnabled()
    fireEvent.change(screen.getByLabelText('Question'), { target: { value: 'q' } })
    expect(screen.getByRole('button', { name: 'Ask' })).toBeEnabled()
  })

  it('re-asks the status while the backend is still checking, without blocking the page', async () => {
    vi.useFakeTimers()
    mocked.fetchRound2Status
      .mockResolvedValueOnce({ checking: true, schema_installed: null, vector_search: { available: false, reason: 'checking availability' } })
      .mockResolvedValue({ checking: false, schema_installed: true, vector_search: { available: true, reason: null } })
    mountView()
    await act(async () => undefined)
    expect(screen.getByRole('checkbox', { name: /Vector search/ })).toBeDisabled()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })
    expect(screen.getByRole('checkbox', { name: /Vector search/ })).toBeEnabled()
    vi.useRealTimers()
  })

  it('reproduces a hidden-set answer from the shipped file, with the replay command and no question text', async () => {
    mocked.loadRound2Submission.mockResolvedValue([record({ qid: 'r2-pub-028' })])
    mocked.loadRound2HiddenSubmission.mockResolvedValue([record({ qid: 'r2-007', status: 'not_in_corpus', answer: null })])
    mountView()
    fireEvent.click(screen.getByRole('button', { name: 'Submitted answers' }))
    expect(await screen.findByText(/Who won the women's 4 × 100 metres relay/)).toBeInTheDocument() // a public question
    fireEvent.click(screen.getByRole('button', { name: 'Hidden set' }))
    expect(await screen.findByRole('option', { name: /r2-007/ })).toBeInTheDocument()
    expect(screen.getByText(/hidden questions are not shown here/)).toBeInTheDocument()
    const cmd = screen.getByLabelText('Replay command')
    expect(cmd).toHaveTextContent('--qids r2-007')
    expect(cmd).toHaveTextContent('R2_LLM_CACHE=replay R2_LLM_CACHE_STRICT=1')
    expect(screen.getByText('Not in corpus')).toBeInTheDocument()
    expect(mocked.askRound2).not.toHaveBeenCalled()
  })
})

describe('Round2View layout and tabs', () => {
  function mountView() {
    return render(
      <MemoryRouter>
        <Round2View />
      </MemoryRouter>,
    )
  }
  beforeEach(() => localStorage.clear())

  it('names the tabs plainly and explains the active one under the tab bar', () => {
    mocked.loadRound2Submission.mockResolvedValue([])
    mountView()
    expect(screen.getByRole('button', { name: 'Ask a question' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText('Runs the agent now against TigerGraph with a live model call.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Submitted answers' }))
    expect(screen.getByText(/Recorded results: nothing is run/)).toBeInTheDocument()
    expect(
      screen.getByText(/Browse the answers and traces we submitted for the public and hidden sets, and copy the command/),
    ).toBeInTheDocument()
    expect(screen.queryByText('Ask live')).toBeNull()
  })

  it('puts the question box before the side column, which holds the statuses, providers and switches', () => {
    mountView()
    const question = screen.getByLabelText('Question')
    const side = screen.getByLabelText('About, statuses and settings')
    expect(question.compareDocumentPosition(side) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(within(side).getByRole('list', { name: 'The three statuses' })).toBeInTheDocument()
    expect(within(side).getByRole('checkbox', { name: 'Empty-result probe + loop hygiene' })).toBeInTheDocument()
  })

  it('keeps About this agent collapsed by default and remembers it being opened', () => {
    const { unmount } = mountView()
    const about = () => screen.getByText('About this agent').closest('details') as HTMLDetailsElement
    expect(about().open).toBe(false)
    about().open = true
    fireEvent(about(), new Event('toggle'))
    expect(localStorage.getItem('ogr-r2-about')).toBe('open')
    unmount()
    mountView()
    expect(about().open).toBe(true)
  })

  it('still works when browser storage is blocked', () => {
    const get = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    mountView()
    expect((screen.getByText('About this agent').closest('details') as HTMLDetailsElement).open).toBe(false)
    get.mockRestore()
  })

  describe('on a narrow screen', () => {
    function narrow(matches: boolean) {
      window.matchMedia = ((q: string) => ({
        matches, media: q, addEventListener: () => undefined, removeEventListener: () => undefined,
      })) as unknown as typeof window.matchMedia
    }
    afterEach(() => {
      // @ts-expect-error the test setup has no matchMedia: restore that state
      delete window.matchMedia
    })

    it('keeps the switches reachable as a one-line "Options (n on)" disclosure right under the question', () => {
      narrow(false)
      mountView()
      const summary = screen.getByText('Options (1 on)')
      const details = summary.closest('details') as HTMLDetailsElement
      expect(details.open).toBe(false)
      const question = screen.getByLabelText('Question')
      const info = screen.getByText('The three statuses')
      expect(question.compareDocumentPosition(summary) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
      expect(summary.compareDocumentPosition(info) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
      summary.click()
      fireEvent(details, new Event('toggle'))
      expect(within(details).getByRole('checkbox', { name: /Graph traversal off/ })).toBeInTheDocument()
    })

    it('counts the switches that are on', () => {
      narrow(false)
      mountView()
      fireEvent.click(screen.getByRole('checkbox', { name: /Graph traversal off/ }))
      expect(screen.getByText('Options (2 on)')).toBeInTheDocument()
    })

    it('shows the switches open on a wide screen', () => {
      narrow(true)
      mountView()
      expect((screen.getByText('Options (1 on)').closest('details') as HTMLDetailsElement).open).toBe(true)
    })
  })
})
