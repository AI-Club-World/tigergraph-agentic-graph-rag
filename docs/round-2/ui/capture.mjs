// Regenerates the Round-2 UI screenshots in this folder. The API is mocked from the shipped public answers, so
// no backend, model or TigerGraph is needed:  cd frontend && npm run build && npx vite preview --port 4173 &
// then:  node ../docs/round-2/ui/capture.mjs   (uses the pre-installed Playwright)
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
const { chromium } = (() => { try { return require('playwright') } catch { return require(require('child_process').execSync('npm root -g').toString().trim() + '/playwright') } })()
const here = path.dirname(fileURLToPath(import.meta.url))
const root = path.resolve(here, '../../..')
const read = (f) => fs.readFileSync(path.join(root, 'submission/round-2', f), 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l))
const pub = read('answers_public.jsonl')
const hid = read('answers_hidden.jsonl')
const answered = pub.find((r) => r.qid === 'r2-pub-006')
const unknown = pub.find((r) => r.qid === 'r2-pub-028')
const BASE = process.env.UI_URL ?? 'http://localhost:4173'

const status = (vector) => ({
  schema_installed: true, checking: false, model: 'configured', llm_provider: 'primary',
  llm_providers: [
    { name: 'primary', model: 'configured primary', healthy: true, last_checked: '2026-01-01T00:00:00Z', reason: null },
    { name: 'gemini', model: 'configured fallback', healthy: true, last_checked: '2026-01-01T00:00:00Z', reason: null },
  ],
  vector_search: vector,
})
const up = { available: true, reason: null }
const noEmb = { available: false, reason: 'EMBEDDING_HOST_URL is not set' }

async function open(browser, width, height, { scheme = 'light', vector = up, run, round } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, colorScheme: scheme })
  const page = await ctx.newPage()
  await page.addInitScript(([s, r]) => { localStorage.setItem('ogr-theme', s); if (r) localStorage.setItem('ogr-round', r) }, [scheme, round])
  const json = (route, body, code = 200) => route.fulfill({ status: code, contentType: 'application/json', body: JSON.stringify(body) })
  await page.route('**/health/**', (r) => json(r, { status: 'ok' }))
  await page.route('**/r2/status', (r) => json(r, status(vector)))
  await page.route('**/r2/submission/public', (r) => json(r, pub))
  await page.route('**/r2/submission/hidden', (r) => json(r, hid))
  await page.route('**/r2/doc/**', (r) => json(r, { doc_id: 'Q1', title: 'Example corpus article', url: null, excerpt: 'The excerpt of the cited corpus document appears here when a citation chip is opened.' }))
  await page.route('**/r2/ask/start', (r) => json(r, { run_id: 'run1' }))
  await page.route('**/r2/ask/run1', (r) => json(r, run ?? { state: 'running', steps: [], elapsed_s: 0, result: null, error: null }))
  await page.route('**/settings', (r) => json(r, { llm_provider: 'openai_compatible', llm_provider_preset: 'nvidia_nim', llm_base_host: 'host', llm_model: 'configured', embedding_model: 'm', embedding_dim: 1 }))
  await page.route('**/settings/providers', (r) => json(r, [{ id: 'nvidia_nim', label: 'NVIDIA NIM', configured: true }]))
  await page.route('**/settings/models**', (r) => json(r, { models: ['configured'], note: null }))
  return { ctx, page }
}

async function shot(page, name, width) {
  await page.waitForTimeout(400)
  await page.screenshot({ path: path.join(here, `${name}-${width}.png`) })
}

const browser = await chromium.launch()
for (const [width, height] of [[1280, 900], [1920, 1080]]) {
  // home (dark at 1920 shows the dark theme; light at 1280)
  let { ctx, page } = await open(browser, width, height, { scheme: width === 1920 ? 'dark' : 'light' })
  await page.goto(BASE)
  await page.getByText('Ask the agent').first().waitFor()
  await shot(page, 'home', width)
  // loader mid-search
  await page.getByRole('button', { name: /Which nation won the most rowing golds/ }).click()
  await page.unroute('**/r2/ask/run1')
  await page.route('**/r2/ask/run1', (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ state: 'running', elapsed_s: 7.2, steps: answered.trace.slice(0, 3), result: null, error: null }) }))
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await page.getByText(/steps? so far/).waitFor({ timeout: 8000 })
  await page.waitForTimeout(1200)
  await shot(page, 'loader', width)
  await ctx.close()

  // answered with trace, and not_in_corpus
  for (const [name, rec] of [['answered', answered], ['not-in-corpus', unknown]]) {
    ;({ ctx, page } = await open(browser, width, height, { run: { state: 'done', steps: rec.trace, elapsed_s: 9.1, result: { ...rec, qid: 'live-demo', graph_backend: 'tigergraph' }, error: null } }))
    await page.goto(BASE)
    await page.getByRole('textbox', { name: 'Question' }).fill('Example question')
    await page.getByRole('button', { name: 'Ask', exact: true }).click()
    await page.getByRole('region', { name: 'Trace' }).waitFor({ timeout: 8000 })
    await page.getByRole('region', { name: 'Answer' }).scrollIntoViewIfNeeded()
    if (rec.citations?.[0]) await page.getByRole('button', { name: new RegExp(rec.citations[0]) }).click()
    await page.getByRole('region', { name: 'Answer' }).scrollIntoViewIfNeeded()
    await shot(page, name, width)
    await ctx.close()
  }

  // reproduce tab (hidden set)
  ;({ ctx, page } = await open(browser, width, height))
  await page.goto(BASE)
  await page.getByRole('button', { name: 'Reproduce a submitted answer' }).click()
  await page.getByRole('button', { name: 'Hidden set' }).click()
  await page.getByLabel('Submitted question').waitFor()
  await page.getByText('Replay command (command line)').click()
  await shot(page, 'reproduce', width)
  await ctx.close()

  // settings toggle
  ;({ ctx, page } = await open(browser, width, height))
  await page.goto(BASE)
  await page.getByRole('button', { name: 'Open settings' }).click()
  await page.getByRole('radio', { name: 'Round 2' }).waitFor()
  await shot(page, 'settings', width)
  await ctx.close()

  // no embeddings: the page is fully usable, only vector search is greyed out
  ;({ ctx, page } = await open(browser, width, height, { vector: noEmb }))
  await page.goto(BASE)
  await page.getByText(/unavailable: EMBEDDING_HOST_URL is not set/).waitFor()
  await page.getByText(/unavailable: EMBEDDING_HOST_URL/).scrollIntoViewIfNeeded()
  await shot(page, 'no-embeddings', width)
  await ctx.close()
}
await browser.close()
