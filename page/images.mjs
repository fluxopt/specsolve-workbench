/**
 * The pictures and the clip of the README: `npm run build`, then `npm run images`. It needs uv, git and ffmpeg.
 *
 * Every picture is of an example that is copied, solved and served for it, so all of them are what the page draws now.
 */
import { execFile, execFileSync, spawn } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { promisify } from 'node:util'

import { chromium } from '@playwright/test'

const IMAGES = join(import.meta.dirname, '..', 'docs', 'images')
const work = mkdtempSync(join(tmpdir(), 'workbench-images-'))
const env = { ...process.env, WORKBENCH_KEY: 'images', WORKBENCH_HOME: join(work, 'home') }
const uv = ['run', '--project', join(import.meta.dirname, '..'), 'workbench']
const workbench = (...args) => promisify(execFile)('uv', [...uv, ...args], { env })
const wait = (ms) => new Promise((done) => setTimeout(done, ms))

/** A dashboard for each of two projects, whose tiles are as large as each other, so that they stand side by side. */
const GALLERY = {
  trade: `
  - {title: How full each line is, show: loading, mark: map, x: origin, to: zone, over: {snapshot: mean}, place: {width: 6, height: 26}}
  - {title: From the fuels to the load, view: energy, mark: sankey, x: source, to: target, y: twh, unit: TWh, place: {width: 6, height: 26}}`,
  regions: `
  - {title: 'What meets the load, a week in June', show: terms.balance, mark: area, x: snapshot, color: term, range: {snapshot: [2030-06-01, 2030-06-07]}, over: {bus: sum}, place: {width: 6, height: 23}}
  - {title: 'Price, hour by week', show: dual(balance) / hours, mark: cells, x: snapshot, y: snapshot.hour, every: {snapshot: week}, over: {bus: mean}, place: {width: 6, height: 23}}`,
}

/** A copy of an example with every scenario solved, and the address it is served at. */
async function serve(name, port, scenarios) {
  const root = join(work, name)
  await workbench('new', root, '--example', name)
  for (const one of scenarios) await workbench('solve', '--project', root, `scenario=${one}`)
  const server = spawn('uv', [...uv, 'serve', '--project', root, '--port', String(port)], { env, stdio: ['ignore', 'pipe', 'inherit'], detached: true })
  await new Promise((done) => server.stdout.once('data', done))
  return { root, at: `http://localhost:${port}`, stop: () => process.kill(-server.pid) }
}

const ffmpeg = (...args) => execFileSync('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...args])

/** A page that is *width* and *height* large, at *path*, with every chart drawn. */
async function open(browser, { at }, path, width, height, scale = 2) {
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: scale })
  await page.goto(`${at}/#key=${env.WORKBENCH_KEY}`)
  await page.goto(`${at}/#/${path}`)
  await page.waitForLoadState('networkidle')
  await wait(1000)
  return page
}

/** A frame around a whole page, which has none on a white ground. */
const FRAME = 'drawbox=color=0xd1d9e0:thickness=2'

/** A picture of the whole page, or of one tile in it. */
async function picture(name, page, of) {
  const file = join(work, `${name}.png`)
  await (of ?? page).screenshot({ path: file })
  ffmpeg('-i', file, ...(of ? [] : ['-vf', FRAME]), '-c:v', 'libwebp', '-quality', '86', join(IMAGES, `${name}.webp`))
}

const tile = (page, title) => page.getByRole('region', { name: title, exact: true })

/** An arrow where the mouse is, which a recording of a page has not. */
const POINTER = () =>
  addEventListener('DOMContentLoaded', () => {
    const arrow = Object.assign(document.createElement('div'), { innerHTML: '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M4 2l15 11-7 1-3 7z" fill="#111" stroke="#fff" stroke-width="1.6"/></svg>' })
    arrow.style.cssText = 'position:fixed;z-index:9999;pointer-events:none;left:600px;top:400px'
    document.body.append(arrow)
    addEventListener('mousemove', ({ clientX, clientY }) => Object.assign(arrow.style, { left: `${clientX - 4}px`, top: `${clientY - 2}px` }), true)
  })

/** What a reader does with a result: look at it, turn it, look closer, and keep it. */
async function clip({ at }) {
  // A recording has the pixels of the screen only where the browser itself is told how dense they are.
  const browser = await chromium.launch({ args: ['--window-size=1200,740', '--force-device-scale-factor=1.5'] })
  const page = await browser.newPage({ viewport: null })
  await page.addInitScript(POINTER)
  await page.goto(`${at}/#key=${env.WORKBENCH_KEY}`)
  await page.goto(`${at}/#/explore?show=p&case=base&case=more_storage`)
  await page.waitForLoadState('networkidle')
  await wait(1500)
  let mouse = [600, 400]
  /** Move as a hand does, slow at both ends. */
  const move = async (x, y, ms = 700) => {
    const [from, steps] = [mouse, Math.round(ms / 25)]
    for (let step = 1; step <= steps; step++) {
      const part = (1 - Math.cos((Math.PI * step) / steps)) / 2
      await Promise.all([page.mouse.move(from[0] + (x - from[0]) * part, from[1] + (y - from[1]) * part), wait(25)])
    }
    mouse = [x, y]
  }
  const to = async (what, [across, down] = [0.5, 0.5], ms = 700) => {
    const box = await what.boundingBox()
    await move(box.x + box.width * across, box.y + box.height * down, ms)
  }
  const click = async (what) => (await to(what), await wait(150), await page.mouse.down(), await page.mouse.up())
  const column = (dim) => page.getByRole('group', { name: `Column ${dim}`, exact: true })

  const frames = []
  await page.screencast.start({ size: { width: 1800, height: 1110 }, quality: 95, onFrame: ({ data, timestamp }) => void frames.push({ data, timestamp }) })
  await wait(900)
  await to(column('tech').locator('button.feature'))
  await page.mouse.down()
  await to(column('scenario'), [0.4, 0.7], 900)
  await wait(500)
  await page.mouse.up()
  await wait(1700)
  await to(column('scenario').locator('button.feature'))
  await page.mouse.down()
  await to(column('tech'), [0.4, 0.7], 900)
  await page.mouse.up()
  await wait(1300)
  await click(page.getByRole('button', { name: 'Change from base' }))
  await wait(1700)
  const plot = page.locator('.zoom')
  await to(plot, [0.42, 0.4])
  await page.mouse.down()
  await to(plot, [0.45, 0.4], 900)
  await page.mouse.up()
  await wait(2000)
  await click(page.getByRole('button', { name: 'Add to dashboard' }))
  await wait(500)
  await click(page.getByPlaceholder('A new dashboard'))
  await page.keyboard.type('Batteries', { delay: 70 })
  await wait(300)
  await click(page.getByRole('button', { name: 'Create' }))
  await page.locator('.dashboard figure').waitFor()
  await wait(500)
  await page.screencast.stop()
  await browser.close()

  const last = { data: frames.at(-1).data, timestamp: frames.at(-1).timestamp + 3000 }
  const list = [...frames, last].map(({ data, timestamp }, at, all) => {
    const file = join(work, `${at}.jpg`)
    writeFileSync(file, data)
    return `file '${file}'\nduration ${((all[at + 1]?.timestamp ?? timestamp) - timestamp) / 1000}`
  })
  writeFileSync(join(work, 'frames.txt'), list.join('\n'))
  return join(work, 'frames.txt')
}

mkdirSync(IMAGES, { recursive: true })
const projects = []
try {
  projects.push(
    ...(await Promise.all([
      serve('trade', 8781, ['base', 'dear_carbon', 'more_grid', 'no_trade']),
      serve('regions', 8782, ['base', 'dear_gas', 'more_storage']),
      serve('pathway', 8783, ['base', 'carbon_cap', 'cheap_solar', 'high_demand', 'no_new_gas']),
    ])),
  )
  const [trade, regions, pathway] = projects
  const browser = await chromium.launch()
  await picture('overview', await open(browser, trade, 'dashboards/overview', 1280, 960))
  const compared = await open(browser, pathway, 'dashboards/overview?case=base&case=carbon_cap&case=cheap_solar', 1280, 960)
  await picture('differences', compared, tile(compared, 'What makes the difference'))

  const scenarios = join(pathway.root, 'data', 'scenario.csv')
  writeFileSync(scenarios, readFileSync(scenarios, 'utf8').replace('cheap_solar,reference,0.6', 'cheap_solar,reference,0.4'))
  await workbench('solve', '--project', pathway.root, 'scenario=cheap_solar')
  await picture('review', await open(browser, pathway, 'review', 1280, 800))

  const frames = await clip(regions)
  for (const [{ root }, tiles] of [[trade, GALLERY.trade], [regions, GALLERY.regions]])
    writeFileSync(join(root, 'dashboards', 'gallery.yaml'), `title: Gallery\nfilters: {scenario: one}\ntiles:${tiles}\n`)
  const traded = await open(browser, trade, 'dashboards/gallery', 1280, 960)
  await picture('flows', traded, tile(traded, 'How full each line is'))
  await picture('sankey', traded, tile(traded, 'From the fuels to the load'))
  const year = await open(browser, regions, 'dashboards/gallery', 1280, 960)
  await picture('balance', year, tile(year, 'What meets the load, a week in June'))
  await picture('prices', year, tile(year, 'Price, hour by week'))
  await browser.close()
  ffmpeg('-f', 'concat', '-safe', '0', '-i', frames, '-vf', `fps=14,${FRAME}`, '-c:v', 'libwebp_anim', '-quality', '70', '-compression_level', '6', '-loop', '0', join(IMAGES, 'explore.webp'))
} finally {
  for (const { stop } of projects) stop()
  rmSync(work, { recursive: true, force: true })
}
