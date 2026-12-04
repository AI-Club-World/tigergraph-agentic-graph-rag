// Records the demo video against the REAL running system: the API (uvicorn), the built web UI, live TigerGraph
// and the configured LLM provider. Nothing is mocked. Run from the repository root:
//
//   python3 -m uvicorn ogr.api.main:app --app-dir backend/src --host 127.0.0.1 --port 8000 &
//   (cd frontend && npm ci && npm run build && npx vite preview --port 5173 --strictPort --host 127.0.0.1 &)
//   node media/video/record_demo.mjs        (uses the pre-installed Playwright; needs .env / environment filled in)
//
// Output (in media/video/out/): demo.webm, captions.srt, timeline.json. demo.mp4 is made from demo.webm by ffmpeg
// (see media/README.md). Captions are injected into the page as an overlay; the SRT is written from the real
// times at which each caption was shown, so it stays in sync with the recording. Only PUBLIC questions are
// asked; the hidden question text is never loaded or shown (the hidden tab shows submitted answers only).
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
const { chromium } = (() => { try { return require('playwright') } catch { return require(require('child_process').execSync('npm root -g').toString().trim() + '/playwright') } })()
const here = path.dirname(fileURLToPath(import.meta.url))
const OUT = path.join(here, 'out')
const BASE = process.env.UI_URL ?? 'http://127.0.0.1:5173/'
const card = (name) => 'file://' + path.join(here, 'cards', `${name}.html`)
fs.rmSync(OUT, { recursive: true, force: true })
fs.mkdirSync(OUT, { recursive: true })

// The public questions used (texts from docs/round-2/data/questions_public.jsonl).
const Q_BEST = "List Kaori Icho's Olympic titles found in the corpus, with weight category and year."      // r2-pub-014
const Q_ABSENT = "Who won the women's 4 × 100 metres relay at the 2028 Summer Olympics?"                       // r2-pub-028
const Q_CONFLICT = "A blog published on July 24 lists Bouchardy third. Does that supersede the athletics jury's result? Explain." // r2-pub-041

const browser = await chromium.launch()
const ctx = await browser.newContext({
  viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1, colorScheme: 'light',
  recordVideo: { dir: OUT, size: { width: 1280, height: 720 } },
})
const page = await ctx.newPage()
const t0 = Date.now()
const now = () => (Date.now() - t0) / 1000

// ---- captions: an overlay in the page, plus the cue list for the SRT
const cues = []
let current = null
let currentText = ''
async function paint() {
  await page.evaluate((text) => {
    // The page shows the serving model's id in the run metrics and on each trace step. This demo blurs those
    // two fields (everything else is the unmodified page); the provider name stays visible.
    if (!document.getElementById('demo-redact')) {
      const st = document.createElement('style')
      st.id = 'demo-redact'
      st.textContent = '.r2-served dd, .r2-trace span.tag[title] { filter: blur(7px); }'
      document.head.appendChild(st)
    }
    let d = document.getElementById('demo-caption')
    if (!d) {
      d = document.createElement('div')
      d.id = 'demo-caption'
      d.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:2147483647;padding:14px 32px 16px;' +
        'background:rgba(12,24,21,.9);color:#fff;font:600 22px/1.35 system-ui,-apple-system,"Segoe UI",sans-serif;' +
        'text-align:center;pointer-events:none'
      document.body.appendChild(d)
    }
    d.textContent = text
    d.style.display = text ? 'block' : 'none'
  }, currentText)
}
async function caption(text) {
  if (current) { current.end = now(); cues.push(current) }
  current = text ? { start: now(), text } : null
  currentText = text
  await paint()
}
async function show(url) { await page.goto(url); await paint() }
const pause = (s) => page.waitForTimeout(s * 1000)
const scrollTo = async (y) => { await page.evaluate((top) => window.scrollTo({ top, behavior: 'smooth' }), y); await pause(1.2) }
async function scrollToRegion(name, extra = -60) {
  const y = await page.getByRole('region', { name, exact: true }).evaluate((el, off) => el.getBoundingClientRect().top + window.scrollY + off, extra)
  await scrollTo(Math.max(0, y))
}

async function ask(question) {
  const box = page.getByRole('textbox', { name: 'Question' })
  await box.click()
  await box.fill('')
  await box.pressSequentially(question, { delay: 26 })
  await pause(0.6)
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
}
async function waitResult() {
  // the previous answer may still be on screen: wait for this run's progress panel to come and go first
  const progress = page.getByRole('region', { name: 'In progress', exact: true })
  await progress.waitFor({ state: 'visible', timeout: 20000 }).catch(() => {})
  await progress.waitFor({ state: 'detached', timeout: 180000 })
  await page.getByRole('region', { name: 'Answer', exact: true }).waitFor({ timeout: 30000 })
}

// ---- 1. title card
await show(card('title'))
await caption('The problem: many documents, sources that disagree, and facts that are not there')
await pause(5)

// ---- 2. architecture card
await show(card('architecture'))
await caption('A typed TigerGraph graph, ten installed GSQL tools, and an agent that plans its own steps')
await pause(7)

// ---- 3. the app
await show(BASE)
await page.getByRole('textbox', { name: 'Question' }).waitFor({ timeout: 30000 })
await caption('The Round 2 page: ask a question and watch the agent query TigerGraph live')
await pause(3)

// ---- 4. a live question: trace, TigerGraph steps, citations
await caption('A live question: the agent plans, then calls installed GSQL queries on TigerGraph')
await ask(Q_BEST)
await waitResult()
await pause(1)
await caption('Status "answered", with citations: only documents a tool actually returned')
await scrollToRegion('Answer', -30)
await pause(2.5)
await page.evaluate(() => { document.getElementById('demo-caption').style.display = 'none' })
await page.screenshot({ path: path.join(OUT, 'ui-answer.png') })   // a still for the social post, without the caption bar
await paint()
const chip = page.locator('[aria-label="Citations"] .cite-toggle').first()
if (await chip.count()) { await chip.click(); await pause(2) }
await caption('Every model call and every TigerGraph call is a trace step: query, parameters, rows, tokens')
await scrollToRegion('Trace', -20)
await pause(2.5)
await scrollTo((await page.evaluate(() => window.scrollY)) + 260)
await pause(2.5)

// ---- 5. not_in_corpus
await scrollTo(0)
await caption('A fact that is not there: the agent searches, then says so')
await ask(Q_ABSENT)
await waitResult()
await pause(1)
await caption('"not_in_corpus": no answer is invented, and the trace shows how hard it looked')
await scrollToRegion('Answer', -30)
await pause(3)
await scrollToRegion('Trace', -20)
await pause(3)

// ---- 6. conflicting sources
await scrollTo(0)
await caption('Conflicting sources: a blog posted later against a signed jury decision')
await ask(Q_CONFLICT)
await waitResult()
await pause(1)
await caption('Source records carry an authority class: a later blog does not override the jury')
await scrollToRegion('Answer', -30)
await pause(5)

// ---- 7. submitted answers and replay
await scrollTo(0)
await page.getByRole('button', { name: 'Submitted answers' }).click()
await page.getByRole('button', { name: 'Public set' }).click()
await page.getByLabel('Submitted question').selectOption('r2-pub-047')
await caption('A submitted partial answer: two sources disagree (42 against 40) and the corpus gives no reason')
await pause(1)
await scrollToRegion('Answer', -30).catch(() => {})
await pause(4)
await scrollTo(0)
await page.getByRole('button', { name: 'Hidden set' }).click()
await page.getByText('Replay command (command line)').click()
await caption('Replay: recorded model responses, TigerGraph queried live: 50 of 50 identical')
await pause(5.5)

// ---- 8. switches
await page.getByRole('button', { name: 'Ask a question' }).click()
await scrollTo(0)
await page.getByRole('checkbox', { name: /Graph traversal off/ }).check()
await caption('Per-question switches: graph traversal off leaves text search only, an ablation')
await pause(2)
await ask(Q_BEST)
await waitResult()
await pause(1)
await caption('The page marks the run as non-default: not the submitted configuration')
await scrollToRegion('Answer', -30)
await pause(4)
await page.getByRole('checkbox', { name: /Graph traversal off/ }).uncheck().catch(() => {})

// ---- 9. results and end
await show(card('results'))
await caption('Submitted run: 92.8% on the public set, 42 / 2 / 6 on the hidden set, replay 50 of 50')
await pause(7)
await show(card('baselines'))
await caption('Same LLM and graph: agent 92.8%, GraphRAG 70.5%, basic RAG 29.1%, at 2.2x GraphRAG\'s tokens')
await pause(9)
await show(card('end'))
await caption('')
await pause(3)

await caption('')
const total = now()
const video = page.video()
await ctx.close()
const src = await video.path()
fs.renameSync(src, path.join(OUT, 'demo.webm'))
await browser.close()

// ---- SRT from the real cue times
const ts = (s) => {
  const ms = Math.round(s * 1000)
  const p = (n, w = 2) => String(n).padStart(w, '0')
  return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`
}
const srt = cues.map((c, i) => `${i + 1}\n${ts(c.start)} --> ${ts(c.end)}\n${c.text}\n`).join('\n')
fs.writeFileSync(path.join(OUT, 'captions.srt'), srt)
fs.writeFileSync(path.join(OUT, 'timeline.json'), JSON.stringify({ total_s: total, cues }, null, 2))
console.log(`recorded ${total.toFixed(1)} s, ${cues.length} captions`)
