import { execFile } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { promisify } from 'node:util'
import { expect, test, type APIRequestContext, type Locator, type Page, type TestInfo } from '@playwright/test'

/** A chart goes into a paper as a script with its numbers in it, which draws it without the workbench. The page is dark here, and paper is not. */
test.use({ viewport: { width: 1280, height: 1000 }, colorScheme: 'dark' })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

const WINTER = {
  title: 'What runs, in "winter"', show: 'p', mark: 'area', x: 'hour', color: 'generator', facet: 'scenario', at: { year: 2045, day: 'winter' },
  lines: ['load', { show: 'load', title: 'the peak', over: { hour: 'max' } }],
} // prettier-ignore

async function dashboard(page: Page, request: APIRequestContext, name: string, ...tiles: object[]) {
  const body = { digest: null, title: name, filters: { scenario: 'many' }, tiles: tiles.map((tile) => ({ tile })) }
  expect((await request.put(`/api/dashboards/${name}`, { data: body })).ok()).toBe(true)
  await page.goto(`/#/dashboards/${name}?case=base&case=carbon_cap`)
  await expect(page.locator('.tile figure').first()).toBeVisible()
  await page.waitForLoadState('networkidle')
}
async function menu(page: Page, name: string): Promise<Locator> {
  await page.getByRole('region', { name, exact: true }).hover()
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
const numbers = (script: string) => /NUMBERS = """\\\n(.*?)"""/s.exec(script)![1]!.trim().split('\n')
/** Draw the script at *path* as its reader would, and read the words and the colours of the figure. */
async function figure(path: string) {
  const { stderr } = await promisify(execFile)('uv', ['run', path])
  expect(stderr, 'it has nothing to complain about').not.toMatch(/\w+Warning/)
  for (const kind of ['pdf', 'png']) expect(existsSync(path.replace(/py$/, kind)), kind).toBe(true)
  const svg = readFileSync(path.replace(/py$/, 'svg'), 'utf8')
  return { words: [...svg.matchAll(/<text[^>]*>([^<]*)<\/text>/g)].map(([, text]) => text), colours: new Set([...svg.matchAll(/(?:fill|stroke): (#[0-9a-f]{6})/g)].map(([, one]) => one)) }
}

test('a chart is a script that draws it, with its numbers, its names and the colours of a light page', async ({ page, request }, info) => {
  test.setTimeout(120_000)
  await dashboard(page, request, 'scripted', WINTER)
  const script = await saved(page, info, await menu(page, WINTER.title), 'Figure as Python')
  expect(script.name).toBe('what-runs-in-winter.py')
  const csv = await saved(page, info, await menu(page, WINTER.title), 'Numbers as CSV')
  const drawn = numbers(script.text).slice(1)
  expect(drawn, 'three plants over a day in two cases, and two lines in each').toHaveLength(2 * 24 * (3 + 2))
  const cells = (rows: string[]) => rows.map((row) => row.split(',').sort().join()).filter((row) => !row.includes('the peak'))
  expect(cells(drawn).sort(), 'with every digit, and a level line at each hour').toEqual(cells(csv.text.trim().split('\r\n').slice(1)).sort())
  const runs = (await (await request.get('/api/cases')).json()) as { case: string; run: string }[]
  const run = runs.find((one) => one.case === 'base')!.run.split('/')[0]
  expect(script.text, 'it says which answer it is of').toContain(`base (run ${run})`)

  const { words, colours } = await figure(script.path)
  for (const word of [WINTER.title, 'base', 'carbon_cap', 'solar', 'wind', 'gas', 'load', 'the peak', 'MW', 'hour'].map((one) => one.replaceAll('"', '&quot;'))) expect(words.map((one) => one!.replaceAll('"', '&quot;'))).toContain(word)
  for (const colour of ['#f2a600', '#257de0', '#00b894']) expect(colours, 'yellow, blue and teal, as on a light page').toContain(colour)
})

test('bars, cells, a change and a duration curve are drawn too, and labels may be any text', async ({ page, request }, info) => {
  test.setTimeout(120_000)
  const at = { year: 2045, day: 'winter', scenario: 'base' }
  const TILES = [
    { title: 'Bars', view: 'headline', mark: 'bar', x: 'cost', y: 'scenario', color: 'scenario' },
    { title: 'Pieces', show: 'total', mark: 'bar', x: 'generator', order: 'size', at: { year: 2045, scenario: 'base' }, lines: [{ show: 'total', title: 'NA, """\\n', at: { year: 2030 } }] },
    { title: 'Cells', show: 'p', mark: 'cells', x: 'hour', y: 'generator', at: { ...at, scenario: 'carbon_cap' }, against: 'base' },
    { title: 'Curve', show: 'p', mark: 'line', duration: ['hour'], color: 'generator', at, axis: [null, 500] },
  ]
  await dashboard(page, request, 'scripts', ...TILES)
  const files = []
  for (const { title } of TILES) files.push(await saved(page, info, await menu(page, title), 'Figure as Python'))
  const [bars, pieces, cells, curve] = await Promise.all(files.map(({ path }) => figure(path)))
  expect(bars!.words).toEqual(expect.arrayContaining(['base', 'carbon_cap', 'cost']))
  expect(pieces!.words).toContain('NA, """\\n')
  expect(pieces!.words.filter((one) => ['solar', 'wind', 'gas'].includes(one!)), 'the largest first').toEqual(['wind', 'solar', 'gas'])
  expect(cells!.words).toEqual(expect.arrayContaining(['change, MW', 'solar', 'wind', 'gas']))
  expect(curve!.words, 'up to where the tile ends its axis').toEqual(expect.arrayContaining(['500', 'h']))
})

test('a map has no script, and says so', async ({ page }) => {
  await page.goto('http://localhost:8769/#/dashboards/lines')
  await expect(page.locator('.tile figure').first()).toBeVisible()
  const item = (await menu(page, 'How full each line is')).getByRole('button', { name: 'Figure as Python' })
  await expect(item).toBeDisabled()
  await expect(item).toHaveAttribute('title', 'Only a chart with axes has a script')
})

test('the explorer gives its chart as the same files, without a dashboard', async ({ page }, info) => {
  await page.goto('/#/explore?show=expression.emissions&mark=line&x=year&color=scenario&case=base&case=carbon_cap')
  await expect(page.locator('main figure').first()).toBeVisible()
  const open = async () => (await page.getByRole('button', { name: 'Export' }).click(), page.locator('.pop'))
  const script = await saved(page, info, await open(), 'Figure as Python')
  expect(numbers(script.text), 'four years in two cases').toHaveLength(1 + 2 * 4)
  expect(script.text).toContain("SERIES = {'base': ('base', '#ee7fac'), 'carbon_cap': ('carbon_cap', '#008a17')}")
  expect((await saved(page, info, await open(), 'Numbers as CSV')).text.trim().split('\r\n')).toHaveLength(1 + 2 * 4)
  const picture = readFileSync((await saved(page, info, await open(), 'Picture as PNG')).path)
  const { width, height } = (await page.locator('main .panels').boundingBox())!
  expect(picture.readUInt32BE(16), 'twice its size').toBeGreaterThanOrEqual(2 * Math.floor(width))
  expect(picture.readUInt32BE(20), 'with the legend over it').toBeGreaterThan(2 * height)
})
