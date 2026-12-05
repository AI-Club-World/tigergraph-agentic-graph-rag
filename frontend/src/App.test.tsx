import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import { reloadRound, setRound } from './useRound'

vi.mock('./config', () => ({ config: { useMockApi: false, apiBaseUrl: '', adminEmail: 'a@b.c' } }))
vi.mock('./useServiceStatus', () => ({
  triggerRecheckOnFailure: vi.fn(),
  useServiceStatus: () => ({
    db: 'ok', llm: 'ok', emb: 'error', dbDetail: '', llmDetail: '', embDetail: 'down', checking: false,
    lastChecked: null, recheck: vi.fn(),
  }),
}))
vi.mock('./useTheme', () => ({ useTheme: () => ({ theme: 'light', toggle: vi.fn() }) }))
vi.mock('./Round2View', () => ({ Round2View: () => <p>ROUND2 PAGE</p> }))
vi.mock('./SearchView', () => ({ SearchView: () => <p>ROUND1 SEARCH</p> }))
vi.mock('./BuildView', () => ({ BuildView: () => <p>BUILD</p> }))
vi.mock('./DashboardPage', () => ({ DashboardPage: () => <p>DASH</p> }))
vi.mock('./HistoryView', () => ({ HistoryView: () => <p>HIST</p> }))
vi.mock('./SettingsPanel', async () => {
  const { useRound } = await import('./useRound')
  return {
    SettingsPanel: () => {
      const [, set] = useRound()
      return <button onClick={() => set('round1')}>choose round 1</button>
    },
  }
})

function mount(path = '/') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  localStorage.clear()
  reloadRound()
})

describe('App rounds', () => {
  it('opens on the Round 2 page, with no Round 1 navigation and no embedding indicator', () => {
    mount()
    expect(screen.getByText('ROUND2 PAGE')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Build' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Dashboard' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'History' })).toBeNull()
    expect(screen.queryByLabelText(/Embedding Model/)).toBeNull()
  })

  it('sends a Round 1 address to the Round 2 page while Round 2 is chosen', () => {
    mount('/build')
    expect(screen.getByText('ROUND2 PAGE')).toBeInTheDocument()
    expect(screen.queryByText('BUILD')).toBeNull()
  })

  it('shows the Round 1 pages and navigation after choosing Round 1, and remembers it', () => {
    mount()
    fireEvent.click(screen.getByRole('button', { name: 'choose round 1' }))
    expect(screen.getByText('ROUND1 SEARCH')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Build' })).toBeInTheDocument()
    expect(screen.getByText('Three-pipeline comparison')).toBeInTheDocument()
    expect(localStorage.getItem('ogr-round')).toBe('round1')
  })

  it('shows no Round 2 menu or page in Round 1, and sends /round2 to the Round 1 home', () => {
    setRound('round1')
    mount('/round2')
    expect(screen.queryByRole('link', { name: /Round 2/ })).toBeNull()
    expect(screen.queryByText('ROUND2 PAGE')).toBeNull()
    expect(screen.getByText('ROUND1 SEARCH')).toBeInTheDocument()
    for (const name of ['Search', 'Build', 'Dashboard', 'History']) {
      expect(screen.getByRole('link', { name })).toBeInTheDocument()
    }
    expect(screen.getAllByRole('link')).toHaveLength(4)
  })
})
