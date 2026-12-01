import type React from 'react'
import { Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { SearchView } from './SearchView'
import { BuildView } from './BuildView'
import { DashboardPage } from './DashboardPage'
import { HistoryView } from './HistoryView'
import { Round2View } from './Round2View'
import { config } from './config'
import { useTheme } from './useTheme'
import { useRound } from './useRound'
import { ServiceStatusBar, ServiceStatusProvider } from './ServiceStatus'
import { SettingsPanel } from './SettingsPanel'
import { ErrorBoundary } from './components/ErrorBoundary'

function RouteBoundary({ children }: { children: React.ReactNode }) {
  // Navigating away from a screen that failed clears the error.
  return <ErrorBoundary resetKey={useLocation().pathname}>{children}</ErrorBoundary>
}

/** Benchmarks and the eval table are tabs of Dashboard; old links keep ?run=. */
function TabRedirect({ tab }: { tab: string }) {
  const params = new URLSearchParams(useLocation().search)
  params.set('tab', tab)
  return <Navigate to={`/dashboard?${params.toString()}`} replace />
}

function SunIcon() {
  return (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
    </svg>
  )
}

function MoonIcon() {
  return (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
    </svg>
  )
}

export function App() {
  const { theme, toggle } = useTheme()
  const [round] = useRound()
  const r2 = round === 'round2'

  return (
    <ServiceStatusProvider>
      <div className="app">
        <header className="app-head">
          <div className="brand">
            <h1>Agentic GraphRAG</h1>
            <span className="muted">{r2 ? 'Round 2 · one cited, traceable agent' : 'Three-pipeline comparison'}</span>
          </div>
          <nav>
            {r2 ? (
              <NavLink to="/" end>
                Ask the agent
              </NavLink>
            ) : (
              <>
                <NavLink to="/" end>
                  Search
                </NavLink>
                <NavLink to="/round2">Round 2 agent</NavLink>
                <NavLink to="/build">Build</NavLink>
                <NavLink to="/dashboard">Dashboard</NavLink>
                <NavLink to="/history">History</NavLink>
              </>
            )}
          </nav>
          <div className="head-right">
            {config.useMockApi && (
              <span className="mock-flag" title="VITE_USE_MOCK_API=true — every screen is served from src/fixtures">
                mock data
              </span>
            )}
            {!config.useMockApi && <ServiceStatusBar showEmbedding={!r2} />}
            <SettingsPanel />
            <button
              type="button"
              className="theme-toggle"
              onClick={toggle}
              aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
              title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
            >
              {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
            </button>
          </div>
        </header>

        <main>
          <RouteBoundary>
          {r2 ? (
            <Routes>
              <Route path="/" element={<Round2View />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          ) : (
            <Routes>
              <Route path="/" element={<SearchView />} />
              <Route path="/round2" element={<Round2View />} />
              <Route path="/build" element={<BuildView />} />
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/benchmarks" element={<TabRedirect tab="runs" />} />
              <Route path="/eval" element={<TabRedirect tab="eval" />} />
              <Route path="/history" element={<HistoryView />} />
              <Route path="*" element={<p className="pad">Not found.</p>} />
            </Routes>
          )}
          </RouteBoundary>
        </main>

        <footer className="app-foot">
          {r2 ? (
            <>
              <span>
                Agentic GraphRAG<strong>TigerGraph · cited answers · full traces</strong>
              </span>
              <span>Unknown is not negative</span>
            </>
          ) : (
            <>
              <span>
                Telemetry framework<strong>Standard RAG · GraphRAG · Agentic GraphRAG</strong>
              </span>
              <span>Deterministic Benchmark Cockpit</span>
            </>
          )}
        </footer>
      </div>
    </ServiceStatusProvider>
  )
}

