// Records the last cards of the video: "What we tried, and why" (six cards) and the end card. The cards are static
// pages in cards/ (numbers copied from docs/round-2/DESIGN-DECISIONS.md, the run reports and COMPARISON.md); no
// system is needed. Run from the repository root:   node media/video/record_cards.mjs
// Output (media/video/out/): cards.webm, cards_timeline.json. assemble.py appends them to demo.webm.
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
const { chromium } = (() => { try { return require('playwright') } catch { return require(require('child_process').execSync('npm root -g').toString().trim() + '/playwright') } })()
const here = path.dirname(fileURLToPath(import.meta.url))
const OUT = path.join(here, 'out')
fs.mkdirSync(OUT, { recursive: true })
const CARDS = path.join(OUT, 'cards_raw')
fs.rmSync(CARDS, { recursive: true, force: true })

// [card, seconds shown, caption]; the end card has no caption
const PLAN = [
  ['tried-1', 14, 'What we tried: 13 ideas screened with paired comparisons; one made it in, at 7.3% fewer tokens'],
  ['tried-2', 14, 'Not adopted for accuracy: compact tool results cost 15 points; the others showed no gain'],
  ['tried-3', 13, 'Why Round 2 uses more tokens than Round 1: every question runs the full loop, and each call resends history'],
  ['tried-4', 15, 'Two token trials, neither adopted: a direct route lost 5.2 points; compression added 3.4% tokens'],
  ['tried-5', 14, 'Optional, not default: vector search, graph traversal off, text tool mode, and the demo-only fallback providers'],
  ['tried-6', 11, 'At a glance: adopted, optional, rejected'],
  ['end', 3, ''],
]
const browser = await chromium.launch()
const ctx = await browser.newContext({
  viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1, colorScheme: 'light',
  recordVideo: { dir: CARDS, size: { width: 1280, height: 720 } },
})
const page = await ctx.newPage()
const t0 = Date.now()
const now = () => (Date.now() - t0) / 1000
const cues = []
for (const [name, secs, text] of PLAN) {
  await page.goto('file://' + path.join(here, 'cards', `${name}.html`))
  await page.evaluate((t) => {
    const d = document.createElement('div')
    d.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:2147483647;padding:14px 32px 16px;' +
      'background:rgba(12,24,21,.9);color:#fff;font:600 22px/1.35 system-ui,-apple-system,"Segoe UI",sans-serif;text-align:center;pointer-events:none'
    d.textContent = t
    d.style.display = t ? 'block' : 'none'
    document.body.appendChild(d)
  }, text)
  const start = now()
  await page.waitForTimeout(secs * 1000)
  if (text) cues.push({ start, end: now(), text })
}
const total = now()
const video = page.video()
await ctx.close()
fs.renameSync(await video.path(), path.join(OUT, 'cards.webm'))
await browser.close()
fs.rmSync(CARDS, { recursive: true, force: true })
fs.writeFileSync(path.join(OUT, 'cards_timeline.json'), JSON.stringify({ total_s: total, cues }, null, 2))
console.log(`recorded ${total.toFixed(1)} s, ${cues.length} captions`)
