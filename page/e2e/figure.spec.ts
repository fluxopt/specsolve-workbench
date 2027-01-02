import { execFile } from 'node:child_process'
import { copyFileSync, mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, join } from 'node:path'
import { promisify } from 'node:util'
import { expect, test, type APIRequestContext, type Locator, type Page, type TestInfo } from '@playwright/test'

/** A chart goes into a paper as the code that draws it. Run on its own, that draws what the page does: each shape and each word, where it is and in its colour. */
test.use({ viewport: { width: 1280, height: 1000 } })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

async function dashboard(page: Page, request: APIRequestContext, name: string, ...tiles: object[]) {
  const body = { digest: null, title: name, filters: { scenario: 'many' }, tiles: tiles.map((tile) => ({ tile })) }
  expect((await request.put(`/api/dashboards/${name}`, { data: body })).ok()).toBe(true)
  await page.goto(`/#/dashboards/${name}?case=base&case=carbon_cap`)
  await expect(page.locator('.tile figure')).not.toHaveCount(0)
  await page.waitForLoadState('networkidle')
  await expect(page.locator('.tile').filter({ has: page.locator('figure') })).toHaveCount(tiles.length)
}
async function menu(page: Page, name: string): Promise<Locator> {
  await page.getByRole('region', { name, exact: true }).first().hover()
  await page.getByRole('button', { name: `More for ${name}`, exact: true }).click()
  return page.locator('.pop')
}
/** The file that *item* of the menu *pop* gives, where it is and what is in it. */
async function saved(page: Page, info: TestInfo, pop: Locator, item: string) {
  const [download] = await Promise.all([page.waitForEvent('download'), pop.getByRole('button', { name: item }).click()])
  const path = info.outputPath(download.suggestedFilename())
  await download.saveAs(path)
  return { path, name: download.suggestedFilename(), text: readFileSync(path, 'utf8') }
}
/** Run the file at *path* as its reader would, in a folder that is in no project, and read the picture. */
async function figure(path: string): Promise<string> {
  const [cwd, name] = [mkdtempSync(join(tmpdir(), 'figure-')), basename(path)]
  copyFileSync(path, join(cwd, name))
  await promisify(execFile)('uvx', ['deno', 'run', '--no-prompt', '--allow-write=.', name], { cwd })
  return readFileSync(join(cwd, name.replace(/ts$/, 'svg')), 'utf8')
}

/** Where each chart in *root* stands, and each word that is in none of them, from the first chart on. */
const placedIn = (root: Element) => {
  const charts = [...root.querySelectorAll<SVGSVGElement>('svg.ts-chart')].map((one) => one.getScreenCTM()!)
  const [{ e: left, f: top }] = charts as [DOMMatrix]
  const words: { what: string; at: number[] }[] = []
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  while (walker.nextNode()) {
    const [text, range] = [walker.currentNode, document.createRange()]
    if (!text.parentElement!.closest('.legend, .scale, figcaption, text') || text.parentElement!.closest('svg.ts-chart')) continue
    if (text.previousSibling?.nodeType === Node.TEXT_NODE) {
      words.at(-1)!.what += text.textContent
      continue
    }
    range.selectNodeContents(text)
    const { x, y } = range.getBoundingClientRect()
    words.push({ what: text.textContent!, at: [x - left, y - top] })
  }
  return { charts: charts.map(({ e, f }) => [e - left, f - top]), words: words.map(({ what, at }) => ({ what: what.trim(), at })).sort((a, b) => a.what.localeCompare(b.what) || a.at[0]! - b.at[0]!) }
}
/** What is drawn in each chart of *root*: the kind and the text of every part, its lengths, and its colours from 0 to 255. */
const drawnIn = (root: Element) => {
  const brush = new OffscreenCanvas(1, 1).getContext('2d', { willReadFrequently: true })!
  const paint = (css: string) => {
    if (css === 'none') return []
    brush.clearRect(0, 0, 1, 1)
    brush.fillStyle = css
    brush.fillRect(0, 0, 1, 1)
    return [...brush.getImageData(0, 0, 1, 1).data]
  }
  const read = (text: string) => (text.match(/-?\d+(\.\d+)?/g) ?? []).map(Number)
  const SHAPE = ['d', 'x', 'y', 'width', 'height', 'x1', 'x2', 'y1', 'y2', 'cx', 'cy', 'r', 'stroke-width', 'stroke-dasharray']
  return [...root.querySelectorAll('svg.ts-chart')].map((svg) => {
    const { e: left, f: top } = (svg as SVGSVGElement).getScreenCTM()!
    /** Where *text* is, however it is anchored, and how long and how large it is. */
    const written = (text: SVGTextContentElement) => {
      const { x, y } = text.getBoundingClientRect()
      const { fontSize, fontWeight } = getComputedStyle(text)
      return [x - left, y - top, text.getComputedTextLength(), ...read(fontSize), ...read(fontWeight)]
    }
    return [...svg.querySelectorAll('path, line, rect, circle, text')]
      .filter((one) => !one.closest('defs, [visibility="hidden"], [class*="crosshair"]'))
      .map((one) => {
        const { fill, stroke } = getComputedStyle(one)
        const lengths = one instanceof SVGTextContentElement ? written(one) : SHAPE.flatMap((name) => read(one.getAttribute(name) ?? (name === 'stroke-width' ? '1' : '')))
        return { what: `${one.tagName} ${one.textContent}`, lengths, colours: [...paint(fill), ...paint(stroke)] }
      })
      .filter(({ what, lengths }) => what.startsWith('text') || lengths.length > 1)
  })
}
/** Compare the picture *svg* with the chart that *tile* has on screen. */
async function same(page: Page, tile: Locator, svg: string, title = '') {
  await expect(tile.locator('.waiting')).toHaveCount(0)
  const sheet = await page.evaluateHandle((text) => {
    const parsed = new DOMParser().parseFromString(text, 'image/svg+xml')
    return document.body.appendChild(document.adoptNode(parsed.documentElement))
  }, svg)
  await page.evaluate(() => document.fonts.ready)
  const [chart, file] = [await tile.evaluate(drawnIn), await sheet.evaluate(drawnIn)]
  const [around, outside] = [await tile.evaluate(placedIn), await sheet.evaluate(placedIn)]
  await sheet.evaluate((one) => one.remove())
  const words = outside.words.filter(({ what }) => what !== title)
  expect(words.map(({ what }) => what), 'the words around the charts').toEqual(around.words.map(({ what }) => what))
  const moved = (some: number[][], others: number[][]) => Math.max(...some.flatMap((one, nth) => one.map((value, part) => Math.abs(value - others[nth]![part]!))))
  expect(moved(outside.charts, around.charts), 'the charts beside each other, in pixels').toBeLessThan(0.1)
  expect(moved(words.map(({ at }) => at), around.words.map(({ at }) => at)), 'the words, whose boxes a browser rounds').toBeLessThanOrEqual(1)
  expect(chart.flat().length, 'a chart has axes, labels and marks').toBeGreaterThan(10)
  expect(file.map((some) => some.map(({ what }) => what)), 'the same parts in the same order').toEqual(chart.map((some) => some.map(({ what }) => what)))
  const apart = chart.flatMap((some, at) =>
    some.flatMap(({ what, lengths, colours }, nth) => {
      const other = file[at]![nth]!
      const isNear = (mine: number[], its: number[], most: number) => mine.length === its.length && mine.every((value, part) => Math.abs(value - its[part]!) <= most)
      return isNear(lengths, other.lengths, 0.1) && isNear(colours, other.colours, 1) ? [] : [{ what, chart: { lengths, colours }, file: { lengths: other.lengths, colours: other.colours } }]
    }),
  )
  expect(apart, 'what is not where it is on the page, or not in its colour').toEqual([])
}

const WINTER = {
  title: 'What runs, in "winter"', show: 'p', mark: 'area', x: 'hour', color: 'generator', facet: 'scenario', at: { year: 2045, day: 'winter' },
  lines: ['load', { show: 'load', title: 'the `peak` of ${load} & <b>', over: { hour: 'max' } }],
} // prettier-ignore

test('a chart is the code that draws it, which draws it as it is on the page', async ({ page, request }, info) => {
  test.setTimeout(120_000)
  await dashboard(page, request, 'coded', WINTER)
  const code = await saved(page, info, await menu(page, WINTER.title), 'Chart as TypeScript')
  expect(code.name).toBe('what-runs-in-winter.ts')
  const runs = (await (await request.get('/api/cases')).json()) as { case: string; run: string }[]
  expect(code.text, 'it says which answer it is of').toContain(`base (run ${runs.find((one) => one.case === 'base')!.run.split('/')[0]}`)
  const svg = await figure(code.path)
  await same(page, page.getByRole('region', { name: WINTER.title, exact: true }).first(), svg, WINTER.title)
  for (const word of [WINTER.title, 'base', 'carbon_cap', 'solar', 'load', 'the `peak` of ${load} &amp; &lt;b>']) expect(svg).toContain(`>${word}</text>`)
})

test('every kind of chart with axes is drawn as it is on the page', async ({ page, request }, info) => {
  test.setTimeout(180_000)
  const at = { year: 2045, day: 'winter', scenario: 'base' }
  const TILES = [
    { title: 'Bars', view: 'headline', mark: 'bar', x: 'cost', y: 'scenario', color: 'scenario' },
    { title: 'Pieces', show: 'total', mark: 'bar', x: 'generator', order: 'size', at: { year: 2045, scenario: 'base' }, lines: [{ show: 'total', title: '*/ `in` 2030\\n', at: { year: 2030 } }] },
    { title: 'Side by side', show: 'total', mark: 'grouped', x: 'year', color: 'generator', facet: 'scenario' },
    { title: 'Cells', show: 'p', mark: 'cells', x: 'hour', y: 'generator', at: { ...at, scenario: 'carbon_cap' }, against: 'base' },
    { title: 'Curve', show: 'p', mark: 'line', duration: ['hour'], color: 'generator', at, axis: [null, 500] },
    { title: 'Across zero', show: 'p', mark: 'area', x: 'hour', color: 'generator', facet: 'day', at: { year: 2045, scenario: 'carbon_cap' }, against: 'base' },
  ]
  await dashboard(page, request, 'codes', ...TILES)
  const files = []
  for (const { title } of TILES) files.push(await saved(page, info, await menu(page, title), 'Chart as TypeScript'))
  expect(files.at(-1)!.text, 'a stack on both sides of zero').toContain('CROSSING')
  const drawn = await Promise.all(files.map(({ path }) => figure(path)))
  for (const [nth, { title }] of TILES.entries()) await test.step(title, () => same(page, page.getByRole('region', { name: title, exact: true }).first(), drawn[nth]!, title))
})

test('a column may have any name, and a tile says which cases it is of, whatever the dashboard keeps', async ({ page, request }, info) => {
  test.setTimeout(120_000)
  const rename = (text: string) => text.replaceAll('"generator"', '"half"').replaceAll('"hour"', '"*/ hour"')
  await page.route('**/api/dashboards/named*', async (route) => {
    if (route.request().method() !== 'GET') return route.continue()
    const response = await route.fetch()
    await route.fulfill({ response, body: rename(await response.text()) })
  })
  const title = 'Across zero'
  const at = { year: 2045, day: 'winter' }
  await dashboard(page, request, 'named', { title, show: 'p', mark: 'area', x: 'hour', color: 'generator', facet: 'scenario', at, against: 'base' }, { title: 'One case', show: 'p', mark: 'line', x: 'hour', color: 'generator', at: { ...at, scenario: 'base' } })
  const code = await saved(page, info, await menu(page, title), 'Chart as TypeScript')
  expect(code.text).toContain('CROSSING')
  await same(page, page.getByRole('region', { name: title, exact: true }).first(), await figure(code.path), title)
  const one = await saved(page, info, await menu(page, 'One case'), 'Chart as TypeScript')
  expect(one.text).toMatch(/Cases: base \(run \w+\)\n/)
  expect(one.text, 'the tile has its own case, and the filter changes nothing').not.toContain('Kept of scenario')
})

test('a dark page gives the code of a light chart, and a tile that shows its table says what to do', async ({ page, request }, info) => {
  await page.emulateMedia({ colorScheme: 'dark' })
  await dashboard(page, request, 'coded-dark', WINTER)
  const code = await saved(page, info, await menu(page, WINTER.title), 'Chart as TypeScript')
  expect(code.text, 'yellow, blue and teal, as on a light page').toContain("const COLORS = new Map([['solar', '#f2a600'], ['wind', '#257de0'], ['gas', '#00b894']])")
  expect(code.text, 'dark letters on white').toContain("const [INK, FIELD, PAPER] = ['#161616', '#8d8d88', '#ffffff']")
  await page.getByRole('region', { name: WINTER.title, exact: true }).getByRole('button', { name: 'Table', exact: true }).click()
  await (await menu(page, WINTER.title)).getByRole('button', { name: 'Chart as TypeScript' }).click()
  await expect(page.getByText('Show the chart of this tile in place of its table.')).toBeVisible()
})

test('a map has no code of its own, and says so', async ({ page }) => {
  await page.goto('http://localhost:8769/#/dashboards/lines')
  await expect(page.locator('.tile figure').first()).toBeVisible()
  const item = (await menu(page, 'How full each line is')).getByRole('button', { name: 'Chart as TypeScript' })
  await expect(item).toBeDisabled()
  await expect(item).toHaveAttribute('title', 'Only a chart with axes has its code')
})

test('the explorer gives its chart as the same files, without a dashboard', async ({ page }, info) => {
  test.setTimeout(120_000)
  await page.goto('/#/explore?show=expression.emissions&mark=line&x=year&color=scenario&case=base&case=carbon_cap')
  await expect(page.locator('main figure').first()).toBeVisible()
  await page.waitForLoadState('networkidle')
  const open = async () => (await page.getByRole('button', { name: 'Export' }).click(), page.locator('.pop'))
  const code = await saved(page, info, await open(), 'Chart as TypeScript')
  await same(page, page.locator('main'), await figure(code.path), 'emissions')
  expect((await saved(page, info, await open(), 'Numbers as CSV')).text.trim().split('\r\n')).toHaveLength(1 + 2 * 4)
  const picture = readFileSync((await saved(page, info, await open(), 'Picture as PNG')).path)
  const { width, height } = (await page.locator('main .panels').boundingBox())!
  expect(picture.readUInt32BE(16), 'twice its size').toBeGreaterThanOrEqual(2 * Math.floor(width))
  expect(picture.readUInt32BE(20), 'with the legend over it').toBeGreaterThan(2 * height)
})
