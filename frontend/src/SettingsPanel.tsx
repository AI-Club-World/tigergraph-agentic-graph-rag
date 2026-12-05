import { Notice } from './components/Notice'
/**
 * SettingsPanel — gear-icon button + slide-over modal for picking
 * the LLM model and embedding model at runtime (no server restart needed).
 */

import { useEffect, useRef, useState } from 'react'
import { EmbeddingSettings } from './components/EmbeddingSettings'
import {
  fetchModels,
  fetchProviders,
  fetchSettings,
  providerIdOf,
  saveSettings,
  type AppSettings,
  type ProviderInfo,
} from './services/settingsService'
import { config } from './config'
import { triggerRecheckOnFailure } from './useServiceStatus'
import { useDialogFocus } from './components/useDialogFocus'
import { useRound } from './useRound'

/** Seconds the panel stays open after a successful Apply. */
export const AUTO_CLOSE_S = 10

// ── Gear icon SVG ─────────────────────────────────────────────────────────────

function GearIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
    </svg>
  )
}

// ── Main component ─────────────────────────────────────────────────────────────

export function SettingsPanel() {
  const [open, setOpen] = useState(false)
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [draft, setDraft] = useState<{ llm_provider: string; llm_model: string } | null>(null)
  const [providers, setProviders] = useState<ProviderInfo[]>([])
  const [models, setModels] = useState<string[]>([])
  const [modelsError, setModelsError] = useState<string | null>(null)
  const [modelsNote, setModelsNote] = useState<string | null>(null)
  const [modelFilter, setModelFilter] = useState('')
  const [customModel, setCustomModel] = useState('')
  const [saving, setSaving] = useState(false)
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null)
  // Seconds until the panel closes itself after a save; null: stays open.
  const [closeIn, setCloseIn] = useState<number | null>(null)
  const modalRef = useRef<HTMLDivElement>(null)
  const [round, setRound] = useRound()

  // Load current settings whenever the panel opens
  useEffect(() => {
    setCloseIn(null)
    if (!open) return
    setFeedback(null)
    fetchSettings()
      .then((s) => {
        setSettings(s)
        setDraft({ llm_provider: providerIdOf(s), llm_model: s.llm_model })
        setCustomModel('')
      })
      .catch(() => setFeedback({ ok: false, text: 'Could not load current settings.' }))
    fetchProviders()
      .then(setProviders)
      .catch(() => setProviders([]))
  }, [open])

  // Live model catalog for the chosen provider
  const draftProvider = draft?.llm_provider
  const isPreset = providers.some((p) => p.id === draftProvider)
  useEffect(() => {
    setModels([])
    setModelsError(null)
    setModelsNote(null)
    setModelFilter('')
    if (!open || !draftProvider || !isPreset) return
    // A slower catalog for a provider the user already left must not land
    // under the one now selected.
    let stale = false
    fetchModels(draftProvider)
      .then((res) => {
        if (stale) return
        setModels(res.models)
        setModelsNote(res.note)
      })
      .catch((e) => { if (!stale) setModelsError(e instanceof Error ? e.message : 'Could not load models') })
    return () => { stale = true }
  }, [open, draftProvider, isPreset])

  // After Apply: count down, then close. Any edit cancels it (see onChange below).
  useEffect(() => {
    if (closeIn === null) return
    if (closeIn <= 0) {
      setOpen(false)
      return
    }
    const timer = setTimeout(() => setCloseIn((n) => (n === null ? null : n - 1)), 1000)
    return () => clearTimeout(timer)
  }, [closeIn])

  // Focus in, Tab trapped, Escape closes (a nested dialog's Escape closes only it).
  useDialogFocus(modalRef, open, () => setOpen(false))

  if (config.useMockApi) return null // settings require live backend (the round choice included)

  async function handleSave() {
    if (!draft) return
    setSaving(true)
    setFeedback(null)
    const effectiveModel = customModel.trim() || draft.llm_model
    try {
      // Only what changed: an unchanged model need not rebuild the LLM. The
      // embedding model switches on its own (EmbeddingSettings), never here.
      // Compared with the provider shown on load: keeping it (e.g. NVIDIA reached
      // through the startup OpenAI-compatible config) changes only the model.
      const providerChanged = settings !== null && draft.llm_provider !== providerIdOf(settings)
      const modelChanged = providerChanged || effectiveModel !== settings?.llm_model
      const updated = await saveSettings({
        ...(providerChanged ? { llm_provider: draft.llm_provider } : {}),
        ...(modelChanged ? { llm_model: effectiveModel } : {}),
      })
      // The health indicator reflects the old model until re-checked.
      triggerRecheckOnFailure()
      setSettings(updated)
      setDraft({ llm_provider: providerIdOf(updated), llm_model: updated.llm_model })
      setCustomModel('')
      const label = providers.find((p) => p.id === providerIdOf(updated))?.label ?? updated.llm_provider
      setFeedback({ ok: true, text: `Saved — all pipelines now use ${label} / ${updated.llm_model}` })
      setCloseIn(AUTO_CLOSE_S)
    } catch (e) {
      setFeedback({ ok: false, text: e instanceof Error ? e.message : 'Save failed' })
    } finally {
      setSaving(false)
    }
  }

  const needle = modelFilter.trim().toLowerCase()
  const shownModels = needle ? models.filter((m) => m.toLowerCase().includes(needle)) : models
  const currentModel = draft?.llm_model ?? ''
  const isCustom = currentModel !== '' && models.length > 0 && !models.includes(currentModel)
  const canApply = !saving && Boolean(customModel.trim() || currentModel)

  return (
    <>
      {/* Trigger button */}
      <button
        id="settings-btn"
        type="button"
        className="theme-toggle"
        onClick={() => setOpen(true)}
        aria-label="Open settings"
        title="Settings — model & embedding"
      >
        <GearIcon />
      </button>

      {/* Modal overlay */}
      {open && (
        <div
          className="settings-backdrop"
          role="presentation"
          onClick={(e) => { if (e.target === e.currentTarget) setOpen(false) }}
        >
          <div
            id="settings-panel"
            className="settings-panel"
            role="dialog"
            aria-modal="true"
            aria-labelledby="settings-title"
            ref={modalRef}
            // Editing after a save means the user is not done: stay open.
            onChange={() => setCloseIn(null)}
          >
            {/* Header */}
            <div className="settings-head">
              <h2 id="settings-title" className="settings-title">
                <GearIcon /> Settings
              </h2>
              <button
                type="button"
                className="settings-close"
                onClick={() => setOpen(false)}
                aria-label="Close settings"
              >
                ✕
              </button>
            </div>

            <fieldset className="settings-fieldset settings-round">
              <legend className="label">Round</legend>
              <div className="r2-mode" role="radiogroup" aria-label="Round">
                <label className={`settings-model-card ${round === 'round2' ? 'selected' : ''}`}>
                  <input type="radio" name="round" checked={round === 'round2'} onChange={() => setRound('round2')} />
                  <span className="settings-model-name">Round 2</span>
                </label>
                <label className={`settings-model-card ${round === 'round1' ? 'selected' : ''}`}>
                  <input type="radio" name="round" checked={round === 'round1'} onChange={() => setRound('round1')} />
                  <span className="settings-model-name">Round 1</span>
                </label>
              </div>
              <p className="muted small">
                Round 2 is the single cited, traceable agent. Round 1 shows the earlier three-pipeline comparison,
                Build, Dashboard and History. Kept in this browser.
              </p>
            </fieldset>

            {!settings && !feedback && (
              <p className="settings-loading muted">Loading current configuration…</p>
            )}

            {feedback && (
              <Notice
                tone={feedback.ok ? 'ok' : 'error'}
                role="status"
                onClose={() => { setFeedback(null); setCloseIn(null) }}
              >
                {feedback.text}
                {closeIn !== null && (
                  <span className="settings-autoclose">
                    {' '}Closing in {closeIn}s ·{' '}
                    <button type="button" className="link" onClick={() => setCloseIn(null)}>
                      Keep open
                    </button>
                  </span>
                )}
              </Notice>
            )}

            {settings && draft && (
              <>
                {/* Provider selector — applies to all three pipelines */}
                <div className="settings-field">
                  <label htmlFor="llm-provider" className="label">Provider</label>
                  <select
                    id="llm-provider"
                    value={draft.llm_provider}
                    onChange={(e) => {
                      const next = e.target.value
                      setDraft((d) => d && { ...d, llm_provider: next, llm_model: next === providerIdOf(settings) ? settings.llm_model : '' })
                      setCustomModel('')
                    }}
                  >
                    {!providers.some((p) => p.id === providerIdOf(settings)) && (
                      <option value={providerIdOf(settings)}>
                        {settings.llm_provider}{settings.llm_base_host ? ` · ${settings.llm_base_host}` : ''} (server default)
                      </option>
                    )}
                    {providers.map((p) => {
                      // The provider serving the model stays selectable even when
                      // its preset key is unset: the startup config has its own.
                      const current = p.id === providerIdOf(settings)
                      return (
                        <option key={p.id} value={p.id} disabled={!p.configured && !current}>
                          {p.label}{p.configured ? '' : current ? ' — server default key' : ' — API key not set'}
                        </option>
                      )
                    })}
                  </select>
                </div>

                {/* LLM model selector */}
                <fieldset className="settings-fieldset">
                  <legend className="label">Intelligent Engine · Model</legend>
                  {modelsNote && <p className="muted small settings-models-note" role="note">{modelsNote}</p>}
                  {models.length > 0 && (
                    <input
                      type="search"
                      className="settings-custom-input"
                      aria-label="Filter models"
                      placeholder={`Filter ${models.length} models by name…`}
                      value={modelFilter}
                      onChange={(e) => setModelFilter(e.target.value)}
                    />
                  )}
                  {models.length > 0 ? (
                    <div className="settings-model-grid">
                      {shownModels.map((m) => (
                        <label
                          key={m}
                          className={`settings-model-card ${draft.llm_model === m && !customModel ? 'selected' : ''}`}
                        >
                          <input
                            type="radio"
                            name="llm_model"
                            value={m}
                            checked={draft.llm_model === m && !customModel}
                            onChange={() => { setDraft((d) => d && { ...d, llm_model: m }); setCustomModel('') }}
                          />
                          <span className="settings-model-name">{m}</span>
                        </label>
                      ))}
                    </div>
                  ) : (
                    <p className="muted small">
                      {modelsError ?? (isPreset ? 'Loading models…' : 'No model list for this provider — enter a model ID.')}
                    </p>
                  )}
                  {models.length > 0 && shownModels.length === 0 && (
                    <p className="muted small">No model matches “{modelFilter}”.</p>
                  )}
                  <div className="settings-custom-row">
                    <label htmlFor="custom-model" className="label">Custom model ID</label>
                    <input
                      id="custom-model"
                      type="text"
                      className="settings-custom-input"
                      placeholder={currentModel || 'e.g. gemini-2.5-pro-preview-06-05'}
                      value={customModel}
                      onChange={(e) => setCustomModel(e.target.value)}
                    />
                    {isCustom && !customModel && (
                      <span className="settings-current-note muted small">
                        Current: <code>{currentModel}</code> (custom)
                      </span>
                    )}
                  </div>
                </fieldset>

                {/* Embedding model: switched through its own decision dialog */}
                {round === 'round1' && <EmbeddingSettings />}

                {/* Actions */}
                <div className="settings-actions">
                  <button type="button" className="secondary" onClick={() => setOpen(false)}>
                    Cancel
                  </button>
                  <button
                    id="settings-save-btn"
                    type="button"
                    className="btn-primary"
                    onClick={handleSave}
                    disabled={!canApply}
                  >
                    {saving ? 'Saving…' : 'Apply'}
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </>
  )
}
