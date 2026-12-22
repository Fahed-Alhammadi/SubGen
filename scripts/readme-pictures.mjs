// Makes the README pictures in docs/assets/ from the screenshots in screenshots/web/: the header, and
// the feature pictures cut down to what they show (no sidebar, no empty space).
// Needs playwright-core and a Chromium. Easiest in the Playwright image, from the project folder:
//   docker run --rm -v "$PWD":/work -w /work mcr.microsoft.com/playwright:v1.66.1-noble \
//     sh -c 'cd /tmp && npm i -s playwright-core@1.66.1 && cd /work && NODE_PATH=/tmp/node_modules node scripts/readme-pictures.mjs'
// Run it again after new screenshots are taken, so a release renews the pictures.
import { createRequire } from 'node:module'
import { fileURLToPath, pathToFileURL } from 'node:url'
import path from 'node:path'

const require = createRequire(path.join(process.env.NODE_PATH || process.cwd(), 'x.js'))
const { chromium } = require('playwright-core')
const root = fileURLToPath(new URL('../', import.meta.url))
const url = (p) => pathToFileURL(root + p).href
const shot = (name) => url(`screenshots/web/${name}.png`)

const browser = await chromium.launch(process.env.CHROME_CHANNEL ? { channel: process.env.CHROME_CHANNEL } : {})
const page = await browser.newPage({ viewport: { width: 1280, height: 560 }, deviceScaleFactor: 1.5 })
await page.goto(url('Website/404.html')) // a page of its own origin, so local files may be shown

const fonts = `
@font-face{font-family:Next;src:url(${url('subgen/static/fonts/atkinson-next-latin.woff2')});font-weight:200 800}
@font-face{font-family:Mono;src:url(${url('subgen/static/fonts/atkinson-mono-latin.woff2')});font-weight:200 800}`

const draw = async (html, file, scale = 1.5) => {
  if (scale !== 1.5) {
    const p2 = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: scale })
    await p2.goto(url('Website/404.html'))
    await render(p2, html, file)
    await p2.close()
    return
  }
  await render(page, html, file)
}
const render = async (p, html, file) => {
  await p.setContent(`<style>*{box-sizing:border-box;margin:0}body{background:transparent}${fonts}</style>${html}`, { waitUntil: 'load' })
  await p.evaluate(() => Promise.all([document.fonts.ready, ...[...document.images].map((i) => i.decode())]))
  await p.locator('#c').screenshot({ path: root + 'docs/assets/' + file, omitBackground: true })
}

// Header: a media timeline under the three things SubGen does, beside the Overview's "Now" panel.
// The waveform is drawn from a fixed formula, so the picture is the same on every run.
// The playhead matches the Overview screenshot beside it: 0:55 of a 1:39 film.
const PH = Math.round(24 + (55 / 99) * 1232)
const bars = []
for (let i = 0; i < 158; i++) {
  const x = 24 + i * 8
  const h = 6 + Math.round(Math.abs(Math.sin(i * 0.37) * Math.cos(i * 0.11) + Math.sin(i * 1.7) * 0.35) * 34)
  bars.push(`<rect x="${x}" y="${478 - h / 2}" width="4" height="${h}" rx="2" fill="${x < PH ? '#6ea2ff' : '#3a3a42'}"/>`)
}
const ticks = []
for (let x = 24; x <= 1256; x += 22) ticks.push(`<path d="M${x} 516V${(x - 24) % 154 === 0 ? 506 : 511}" stroke="#4a4a52" stroke-width="1.5"/>`)
await draw(`<style>
#c{position:relative;width:1280px;height:560px;background:#09090b;border-radius:22px;overflow:hidden;font-family:Next;color:#f4f4f5;-webkit-font-smoothing:antialiased}
svg{position:absolute;inset:0}
.b{position:absolute;left:56px;top:46px;display:flex;align-items:center;gap:14px;font-weight:700;font-size:28px;letter-spacing:-.01em}
.v{position:absolute;left:56px;top:128px;display:grid;gap:16px}
.v strong{display:block;font-size:52px;line-height:56px;font-weight:700;letter-spacing:-.03em}.v strong i{font-style:normal;color:#6ea2ff}
.v p{font-size:17px;color:#a1a1aa;margin-top:2px}
.n{position:absolute;left:600px;top:118px;width:652px;height:242px;border-radius:14px;border:1px solid #2e2e34;overflow:hidden;box-shadow:0 30px 80px -20px #000}
.n img{position:absolute;width:1152px;left:-218px;top:-100px}
.t{position:absolute;top:524px;font-family:Mono;font-size:13px;color:#71717a}
.ph{position:absolute;font-family:Mono;font-size:13px;font-weight:700;color:#09090b;background:#f4f4f5;border-radius:5px;padding:2px 6px}
</style>
<div id="c"><svg viewBox="0 0 1280 560" fill="none">${bars.join('')}${ticks.join('')}<path d="M${PH} 452V516" stroke="#f4f4f5" stroke-width="2"/></svg>
<div class="b"><img src="${url('Website/favicon.svg')}" width="44" alt="">SubGen</div>
<div class="v">
<div><strong>Hear<i>.</i></strong><p>Whisper turns speech into text, on your server</p></div>
<div><strong>Translate<i>.</i></strong><p>Local models, no cloud service</p></div>
<div><strong>Write<i>.</i></strong><p>SRT, ASS or WebVTT beside every video</p></div>
</div>
<div class="n"><img src="${shot('dashboard')}" alt=""></div>
<span class="ph" style="left:${PH - 22}px;top:426px">0:55</span>
<span class="t" style="left:24px">0:00</span><span class="t" style="left:618px">0:49</span><span class="t" style="left:1214px">1:39</span>
</div>`, 'header.png')

// Feature pictures. The screenshots are 1440 x 900 CSS pixels; the sidebar takes the first 232.
// [screenshot, file, top, height]: the part worth showing, from the page title or the content down.
for (const [name, file, top, height] of [
  ['editor', 'editor', 140, 640],
  ['library', 'library', 24, 440],
  ['studio', 'studio', 140, 300],
  ['models', 'models', 136, 604],
]) {
  await draw(`<div id="c" style="width:1168px;height:${height}px;overflow:hidden;border-radius:14px;background:#161618;position:relative"><img src="${shot(name)}" style="position:absolute;width:1440px;left:-252px;top:-${top}px"></div>`, file + '.png', 1)
}
await browser.close()
