import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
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
    fireEvent.click(screen.getByRole('button', { name: 'Load from submission' }))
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
    fireEvent.click(screen.getByRole('button', { name: 'Load from submission' }))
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
    expect(mocked.askRound2).toHaveBeenCalledWith('q', { probe_hygiene: true, graph_off: false, vector_search: false })
    expect(screen.queryByText(/Non-default settings/)).not.toBeInTheDocument()
  })

  it('sends graph off and labels the result as non-default', async () => {
    mocked.askRound2.mockResolvedValue(record())
    mount()
    fireEvent.click(screen.getByRole('checkbox', { name: 'Graph traversal off (text search only, ablation)' }))
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText(/Non-default settings, live model call, not the submitted configuration/))
      .toBeInTheDocument()
    expect(mocked.askRound2).toHaveBeenCalledWith('q', { probe_hygiene: true, graph_off: true, vector_search: false })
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
    expect(mocked.askRound2).toHaveBeenCalledWith('q', { probe_hygiene: true, graph_off: false, vector_search: false })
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
    expect(mocked.askRound2).toHaveBeenCalledWith('q', { probe_hygiene: true, graph_off: false, vector_search: true })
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
