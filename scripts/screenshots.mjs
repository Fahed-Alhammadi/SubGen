// Takes the screenshots in screenshots/web/ (dark), screenshots/web/light/ and screenshots/web/mobile/ from a running
// SubGen with sample data, and copies the website's set into Website/assets/screenshots/.
//
// What it needs:
// - a SubGen at BASE (default http://127.0.0.1:18080) with media mounted at /media/movies (Desert Road, La Ville,
//   Night Train) and /media/series, and a Studio file at UPLOAD. CONTRIBUTING.md, "Screenshots", has the commands.
// - playwright-core and a Chromium (the Playwright image has both). Chromium plays VP9/Opus, not H.264.
// - SUBGEN_ADMIN_PASSWORD in the environment: the demo instance's password.
//
//   node scripts/screenshots.mjs setup   # wait for models, add libraries, scan, upload, wait for the jobs
//   node scripts/screenshots.mjs shots   # every page; starts one fresh job for the Overview and Queue shots
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import fs from 'node:fs'
import path from 'node:path'

const require = createRequire(path.join(process.env.NODE_PATH || process.cwd(), 'x.js'))
const { chromium } = require('playwright-core')
const root = fileURLToPath(new URL('../', import.meta.url))
const BASE = process.env.BASE || 'http://127.0.0.1:18080'
const USER = process.env.SUBGEN_ADMIN_USERNAME || 'admin'
const PASS = process.env.SUBGEN_ADMIN_PASSWORD
const UPLOAD = process.env.UPLOAD || '/demo/upload/Interview - Marie (raw).mp4'
const OUT = process.env.OUT || root + 'screenshots/web/'
if (!PASS) throw new Error('set SUBGEN_ADMIN_PASSWORD')
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a)

const browser = await chromium.launch()

// A signed-in browser context with its own API helper.
async function session(opts = {}) {
  const ctx = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 }, colorScheme: 'dark', ...opts })
  const r = await ctx.request.post('/api/login', { form: { username: USER, password: PASS } })
  if (!r.ok()) throw new Error('sign-in failed: ' + r.status())
  const csrf = (await ctx.cookies()).find((c) => c.name === 'subgen_csrf').value
  const api = async (method, url, data, extra = {}) => {
    const res = await ctx.request.fetch(url, { method, data, ...extra, headers: { 'x-csrf-token': csrf, ...extra.headers } })
    if (!res.ok()) throw new Error(`${method} ${url}: ${res.status()} ${await res.text()}`)
    return res.json()
  }
  return { ctx, api }
}

async function waitFor(what, fn, ms = 3600_000, every = 5000) {
  const end = Date.now() + ms
  for (;;) {
    const v = await fn()
    if (v) return v
    if (Date.now() > end) throw new Error('timed out waiting for ' + what)
    await sleep(every)
  }
}

const activeJobs = (api) => api('GET', '/api/jobs?status=active&limit=1').then((j) => j.total)

async function setup() {
  const { api } = await session()
  log('waiting for the selected models')
  await waitFor('models', async () => (await api('GET', '/api/models')).selected.every((m) => m.installed))
  const models = await api('GET', '/api/models')
  if (!models.installed.some((m) => m.repo_id === 'Systran/faster-whisper-tiny')) {
    await api('POST', '/api/models/download', { kind: 'whisper', repo_id: 'Systran/faster-whisper-tiny' })
  }
  const libs = await api('GET', '/api/libraries')
  if (!libs.length) {
    await api('POST', '/api/libraries', { name: 'Movies', path: '/media/movies', languages: ['en', 'ar'], formats: ['srt'] })
    await api('POST', '/api/libraries', { name: 'Series', path: '/media/series', languages: ['en'], formats: ['srt'] })
  }
  log('scan', JSON.stringify(await api('POST', '/api/libraries/scan')))
  if (!(await api('GET', '/api/uploads')).length) {
    const item = await api('POST', '/api/uploads?filename=' + encodeURIComponent(path.basename(UPLOAD)), undefined, {
      headers: { 'content-type': 'application/octet-stream' }, data: fs.readFileSync(UPLOAD),
    })
    await api('POST', `/api/media/${item.id}/generate`, { languages: ['en', 'ar', 'es', 'de'], formats: ['srt'] })
  }
  log('waiting for the jobs')
  await waitFor('jobs', async () => (await activeJobs(api)) === 0)
  const failed = await api('GET', '/api/jobs?status=failed')
  log('done;', failed.total, 'failed')
}

// Screenshots of one page in one look. prepare(page) runs after the page has settled.
async function shoot(ctx, url, file, prepare) {
  const page = await ctx.newPage()
  await page.goto(url)
  await page.waitForLoadState('networkidle').catch(() => {})
  await page.evaluate(() => document.fonts.ready)
  await sleep(600)
  if (prepare) await prepare(page)
  fs.mkdirSync(path.dirname(file), { recursive: true })
  await page.screenshot({ path: file })
  await page.close()
  log('saved', path.relative(root, file))
}

async function shots() {
  const looks = {
    dark: { dir: OUT, opts: {} },
    light: { dir: OUT + 'light/', opts: { colorScheme: 'light' } },
    mobile: { dir: OUT + 'mobile/', opts: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
  }
  const ctxs = {}
  for (const [k, v] of Object.entries(looks)) ctxs[k] = await session(v.opts)
  const { api } = ctxs.dark
  // Finished downloads stay listed until dismissed; the Models page reads better without them.
  for (const d of (await api('GET', '/api/models')).downloads) {
    if (d.status === 'completed') await api('DELETE', `/api/models/downloads/${d.id}`)
  }
  const libs = await api('GET', '/api/libraries')
  const movies = libs.find((l) => l.name === 'Movies')
  const media = (await api('GET', `/api/media?library_id=${movies.id}`)).items
  const desert = media.find((m) => m.name.startsWith('Desert Road'))
  const editorJob = desert.subtitles.find((s) => s.language === 'en').job_id

  const editor = async (page) => {
    await page.evaluate(() => {
      const v = document.querySelector('video')
      v.currentTime = 4.2
      v.dispatchEvent(new Event('timeupdate'))
    })
    await sleep(900)
  }
  const pages = [
    ['libraries', '/libraries'], ['library', `/libraries/${movies.id}`], ['studio', '/studio'],
    ['editor', `/editor/${editorJob}`, editor], ['models', '/models'], ['settings', '/settings'],
    ['system', '/system'], ['about', '/about'],
  ]
  for (const [name, url, prep] of pages) {
    for (const look of ['dark', 'light']) await shoot(ctxs[look].ctx, url, looks[look].dir + name + '.png', prep)
  }
  for (const [name, url, prep] of pages.filter(([n]) => ['about', 'editor'].includes(n))) {
    await shoot(ctxs.mobile.ctx, url, looks.mobile.dir + name + '.png', prep)
  }

  // Signed out: the sign-in page.
  for (const look of ['dark', 'light']) {
    const ctx = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 }, ...looks[look].opts, colorScheme: look === 'light' ? 'light' : 'dark' })
    await shoot(ctx, '/login', looks[look].dir + 'login.png')
    await ctx.close()
  }

  // Overview and Queue while a job runs: Night Train again, with a vocabulary prompt so Whisper runs fresh (the
  // prompt is part of the transcript cache key), and a few jobs waiting behind it.
  const night = media.find((m) => m.name.startsWith('Night Train'))
  const ville = media.find((m) => m.name.startsWith('La Ville'))
  const upload = (await api('GET', '/api/uploads'))[0]
  await api('POST', `/api/media/${night.id}/generate`, { languages: ['en'], formats: ['srt'], priority: 10,
    options: { initial_prompt: `Night train, conductor, platform. ${new Date().toISOString()}` } })
  await api('POST', `/api/media/${night.id}/generate`, { languages: ['ar'], formats: ['srt'] })
  await api('POST', `/api/media/${upload.id}/generate`, { languages: ['es'], formats: ['srt'] })
  await api('POST', `/api/media/${ville.id}/generate`, { languages: ['en'], formats: ['srt'] })
  log('waiting for Night Train to reach about 40%')
  await waitFor('progress', async () => {
    const run = (await api('GET', '/api/jobs?status=processing')).items[0]
    return run && run.stage === 'transcribing' && run.progress >= 35
  }, 600_000, 400) // on a fast CPU this stage lasts only seconds
  for (const look of ['dark', 'light']) {
    await shoot(ctxs[look].ctx, '/', looks[look].dir + 'dashboard.png')
    await shoot(ctxs[look].ctx, '/queue', looks[look].dir + 'queue.png')
  }
  await shoot(ctxs.mobile.ctx, '/', looks.mobile.dir + 'dashboard.png')
  await shoot(ctxs.mobile.ctx, '/queue', looks.mobile.dir + 'queue.png')
  log('letting the queue finish')
  await waitFor('jobs', async () => (await activeJobs(api)) === 0)

  // The website shows the dark set.
  for (const f of fs.readdirSync(root + 'Website/assets/screenshots')) {
    fs.copyFileSync(OUT + f, root + 'Website/assets/screenshots/' + f)
  }
}

try {
  if (process.argv[2] === 'setup') await setup()
  else if (process.argv[2] === 'shots') await shots()
  else throw new Error('usage: screenshots.mjs setup|shots')
} finally {
  await browser.close()
}
