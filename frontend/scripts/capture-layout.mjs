// Screenshots of the Round-2 page layout with the API mocked (no backend, model or TigerGraph needed).
// The mock serves the shipped public and hidden answers from ../submission/round-2 and one of them as the result
// of "Ask". Usage:
//   cd frontend && npm run build && npx vite preview --port 4173 &
//   node scripts/capture-layout.mjs <output-dir> [base-url]        (default base-url http://localhost:4173)
// Writes ask-idle, ask-result, submitted and round1 at 1440 and 390 px, light and dark, as <name>-<width>-<theme>.png.
// Uses the Playwright of the environment (global install or this project's).
import { createRequire } from 'node:module'
import { execSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
const { chromium } = (() => {
  try { return require('playwright') } catch { return require(`${execSync('npm root -g').toString().trim()}/playwright`) }
})()

const out = process.argv[2]
if (!out) { console.error('usage: node scripts/capture-layout.mjs <output-dir> [base-url]'); process.exit(2) }
fs.mkdirSync(out, { recursive: true })
const BASE = process.argv[3] ?? process.env.UI_URL ?? 'http://localhost:4173'
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const read = (f) => fs.readFileSync(path.join(root, 'submission/round-2', f), 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l))
const pub = read('answers_public.jsonl')
const hid = read('answers_hidden.jsonl')
const answered = pub.find((r) => r.qid === 'r2-pub-006')
const QUESTION = 'Which nation won the most wrestling gold medals at the 2024 Summer Olympics, and how many?'

const status = {
  schema_installed: true, checking: false, model: 'configured', llm_provider: 'primary',
  llm_providers: [
    { name: 'primary', model: 'configured primary', healthy: true, last_checked: '2026-01-01T00:00:00Z', reason: null },
    { name: 'gemini', model: 'configured fallback', healthy: true, last_checked: '2026-01-01T00:00:00Z', reason: null },
  ],
  vector_search: { available: false, reason: 'EMBEDDING_HOST_URL is not set' },
}

async function open(browser, width, height, { scheme, round, done } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, colorScheme: scheme })
  const page = await ctx.newPage()
  await page.addInitScript(([s, r]) => { localStorage.setItem('ogr-theme', s); if (r) localStorage.setItem('ogr-round', r) }, [scheme, round])
  const json = (route, body) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
  await page.route('**/health/**', (r) => json(r, { status: 'ok' }))
  await page.route('**/r2/status', (r) => json(r, status))
  await page.route('**/r2/submission/public', (r) => json(r, pub))
  await page.route('**/r2/submission/hidden', (r) => json(r, hid))
  await page.route('**/r2/doc/**', (r) => json(r, { doc_id: 'Q1', title: 'Example corpus article', url: null, excerpt: 'Excerpt of the cited document.' }))
  await page.route('**/r2/ask/start', (r) => json(r, { run_id: 'run1' }))
  await page.route('**/r2/ask/run1', (r) => json(r, done ?? { state: 'running', steps: [], elapsed_s: 0, result: null, error: null }))
  return { ctx, page }
}

const browser = await chromium.launch()
const shoot = async (page, name) => { await page.waitForTimeout(500); await page.screenshot({ path: path.join(out, `${name}.png`) }) }
const done = { state: 'done', steps: answered.trace, elapsed_s: 9, result: { ...answered, qid: 'live-demo', graph_backend: 'tigergraph' }, error: null }
for (const [w, h] of [[1440, 900], [390, 844]]) {
  for (const scheme of ['light', 'dark']) {
    const t = `${w}-${scheme}`
    let { ctx, page } = await open(browser, w, h, { scheme })
    await page.goto(BASE); await page.getByText('About this agent').waitFor(); await shoot(page, `ask-idle-${t}`)
    await ctx.close()
    ;({ ctx, page } = await open(browser, w, h, { scheme, done }))
    await page.goto(BASE)
    await page.getByRole('textbox', { name: 'Question' }).fill(QUESTION)
    await page.getByRole('button', { name: 'Ask', exact: true }).click()
    await page.getByRole('region', { name: 'Trace' }).waitFor({ timeout: 8000 })
    await page.evaluate(() => window.scrollTo(0, 0)); await shoot(page, `ask-result-${t}`)
    await ctx.close()
    ;({ ctx, page } = await open(browser, w, h, { scheme }))
    await page.goto(BASE); await page.getByRole('button', { name: 'Submitted answers' }).click()
    await page.getByLabel('Submitted question').waitFor(); await shoot(page, `submitted-${t}`)
    await ctx.close()
    ;({ ctx, page } = await open(browser, w, h, { scheme, round: 'round1' }))
    await page.goto(BASE); await page.waitForTimeout(800); await shoot(page, `round1-${t}`)
    await ctx.close()
  }
}
await browser.close()
console.log(`wrote screenshots to ${out}`)
