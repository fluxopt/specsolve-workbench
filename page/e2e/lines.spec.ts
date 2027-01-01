import { readFileSync } from 'node:fs'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/** A dashboard file may have lines over a chart. The page has nothing to make one with, so it draws them, and loses none. */
test.use({ viewport: { width: 1280, height: 1000 } })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

const AT = { year: 2045, day: 'winter' }
const LOAD = { show: 'load', title: '', at: {}, over: {} }
const PEAK = { show: 'load', title: 'the peak', at: {}, over: { hour: 'max' } }
const WINTER = { title: 'What runs', show: 'p', mark: 'area', x: 'hour', color: 'generator', facet: 'scenario', at: AT, lines: [LOAD, PEAK] }

async function dashboard(page: Page, request: APIRequestContext, name: string, ...tiles: object[]) {
  const body = { digest: null, title: name, filters: { scenario: 'many' }, tiles: tiles.map((tile) => ({ tile })) }
  expect((await request.put(`/api/dashboards/${name}`, { data: body })).ok()).toBe(true)
  await page.goto(`/#/dashboards/${name}?case=base&case=carbon_cap`)
  await expect(page.locator('.tile figure').first()).toBeVisible()
  await page.waitForLoadState('networkidle')
}
const region = (page: Page, name: string) => page.getByRole('region', { name, exact: true })
const legend = (page: Page) => page.locator('.legend li').allInnerTexts()
/** The lines that a panel has in ink: how each is dashed, and the height of all its points. */
const inked = (page: Page, panel = 0) =>
  page
    .locator('main figure')
    .nth(panel)
    .locator('path[stroke="var(--ink)"]')
    .evaluateAll((all) => all.map((one) => ({ dash: one.getAttribute('stroke-dasharray'), d: one.getAttribute('d')! })))
const heights = (d: string) => [...d.matchAll(/,([\d.]+)/g)].map(([, y]) => Number(y))
const lines = async (request: APIRequestContext, name: string) =>
  ((await (await request.get(`/api/dashboards/${name}`)).json()) as { tiles: { lines: unknown[] }[] }).tiles.map((tile) => tile.lines)
const more = async (page: Page, name: string, what: string) => {
  await region(page, name).hover()
  await page.getByRole('button', { name: `More for ${name}`, exact: true }).click()
  await page.locator('.pop').getByRole('button', { name: what }).click()
}

test('a line runs over the chart on its axis, and the legend, the pointer and the table name it', async ({ page, request }) => {
  await dashboard(page, request, 'lined', WINTER)
  expect(await legend(page)).toEqual(['solar', 'wind', 'gas', 'load', 'the peak'])
  for (const panel of [0, 1]) {
    const [load, peak] = await inked(page, panel)
    expect(heights(load!.d), 'a number an hour').toHaveLength(24)
    expect(new Set(heights(peak!.d)).size, 'a line without an hour is level').toBe(1)
    expect(heights(peak!.d)[0], 'and touches the other at its highest').toBeCloseTo(Math.min(...heights(load!.d)), 1)
    expect([load!.dash, peak!.dash]).toEqual([null, '7 4'])
  }
  const plot = (await page.locator('main figure svg').first().boundingBox())!
  await page.mouse.move(plot.x + plot.width / 2, plot.y + plot.height / 2)
  const said = page.locator('.ts-chart-tooltip').first()
  await expect(said).toContainText('together')
  await expect(said).toContainText('load')
  const rows = (await said.innerText()).split('\n').filter(Boolean)
  const number = (name: string) => rows[rows.indexOf(name) + 1]
  expect(number('together'), 'what runs is what is asked for, so a line is not added to it').toBe(number('load'))

  await region(page, 'What runs').getByRole('button', { name: 'Table' }).click()
  await expect(page.locator('.grid').first().locator('tbody th')).toHaveText(['solar', 'wind', 'gas', 'load', 'the peak'])
  const of = (name: string) => page.locator('.grid').first().getByRole('row', { name: new RegExp(`^${name}`) }).locator('td').allInnerTexts()
  expect(new Set(await of('the peak')).size).toBe(1)
  expect(await of('load')).toContain((await of('the peak'))[0])
})

test('the file of numbers has a line under what it goes over', async ({ page, request }) => {
  await dashboard(page, request, 'numbers-lined', { ...WINTER, lines: ['load'] })
  const download = page.waitForEvent('download')
  await more(page, 'What runs', 'Numbers as CSV')
  const [head, ...rows] = readFileSync(await (await download).path(), 'utf8').replace('\ufeff', '').trim().split('\r\n')
  expect(head).toBe('scenario,generator,hour,value,drawn over it')
  expect(rows.filter((row) => row.endsWith(',load'))).toHaveLength(2 * 24)
  expect(rows.filter((row) => row.endsWith(','))).toHaveLength(2 * 24 * 3)
})

test('over bars that each have a name, a line is a piece at each', async ({ page, request }) => {
  const bars = { title: 'Built', show: 'total', mark: 'bar', x: 'generator', facet: 'scenario', at: { year: 2045 } }
  await dashboard(page, request, 'pieces', { ...bars, lines: [{ show: 'total', title: 'in 2030', at: { year: 2030 } }] })
  expect(await legend(page), 'a chart without colours says what its own are').toEqual(['total', 'in 2030'])
  expect((await inked(page))[0]!.d.match(/M/g)).toHaveLength(3)
})

test('a line higher than the chart is inside it', async ({ page, request }) => {
  await dashboard(page, request, 'high', { ...WINTER, color: null, show: 'load', mark: 'line', at: { year: 2030, day: 'summer' }, lines: [{ show: 'load', title: 'later', at: AT }] })
  const [later] = await inked(page)
  expect(Math.min(...heights(later!.d))).toBeGreaterThan(0)
  await expect(page.locator('.note.warning')).toHaveCount(0)
})

test('a line goes on where the chart has no number', async ({ page, request }) => {
  await page.route('**/api/dashboards/gap?*', async (route) => {
    const dashboard = await (await route.fetch()).json()
    dashboard.tiles[0].rows = dashboard.tiles[0].rows.filter((row: { hour: number }) => row.hour < 12)
    await route.fulfill({ json: dashboard })
  })
  await dashboard(page, request, 'gap', { ...WINTER, lines: ['load'] })
  expect(heights((await inked(page))[0]!.d)).toHaveLength(24)
  await region(page, 'What runs').hover()
  await region(page, 'What runs').getByRole('button', { name: 'Table' }).click()
  await expect(page.locator('.grid').first().locator('thead th')).toHaveCount(25)
})

test('a tile keeps its lines through every change, until they are taken away', async ({ page, request }) => {
  await dashboard(page, request, 'keeps', WINTER)
  await more(page, 'What runs', 'Duplicate')
  await page.getByLabel('Title of What runs', { exact: true }).fill('Winter')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Your changes are not in')).toHaveCount(0)
  expect(await lines(request, 'keeps')).toEqual([WINTER.lines, WINTER.lines])
  await more(page, 'Winter', 'Without its lines')
  await expect(region(page, 'Winter').locator('.legend li')).toHaveText(['solar', 'wind', 'gas'])
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Your changes are not in')).toHaveCount(0)
  expect(await lines(request, 'keeps')).toEqual([[], WINTER.lines])
})

test('Explore draws the chart alone, says what the dashboard has over it, and an update keeps it', async ({ page, request }) => {
  await dashboard(page, request, 'explored', { ...WINTER, lines: ['load'] })
  await region(page, 'What runs').hover()
  await region(page, 'What runs').getByRole('button', { name: 'Open' }).click()
  await expect(page.getByText('The dashboard also has a line for load over this, which an update keeps.')).toBeVisible()
  expect(await legend(page)).toEqual(['solar', 'wind', 'gas'])
  await page.getByRole('button', { name: 'Bars', exact: true }).click()
  await expect(page.getByText('which an update keeps')).toBeVisible()
  await page.getByRole('button', { name: 'Update “What runs”' }).click()
  await expect(page.locator('.legend li').filter({ hasText: 'load' })).toBeVisible()
  expect(await lines(request, 'explored')).toEqual([[LOAD]])
})

test('an update leaves out a line that cannot go over the chart any more, and Explore says so first', async ({ page, request }) => {
  await dashboard(page, request, 'unfit', { ...WINTER, lines: ['load'] })
  await region(page, 'What runs').hover()
  await region(page, 'What runs').getByRole('button', { name: 'Open' }).click()
  await expect(page.getByText('which an update keeps')).toBeVisible()
  await page.getByRole('button', { name: 'Table', exact: true }).click()
  await expect(page.getByText('The dashboard has a line for load, which cannot go over this chart as it is now. An update leaves that out.')).toBeVisible()
  await page.getByRole('button', { name: 'Update “What runs”' }).click()
  await expect(page).toHaveURL(/dashboards\/unfit/)
  expect(await lines(request, 'unfit')).toEqual([[]])
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('a line that cannot be drawn says so under the chart, which stays, and one click takes it away', async ({ page, request }) => {
  const energy = { show: 'load', title: 'energy', over: { day: 'sum', hour: 'sum' } }
  await dashboard(page, request, 'refused', { ...WINTER, title: 'Energy', lines: [energy] }, { ...WINTER, title: 'Fine' })
  await expect(region(page, 'Energy').getByRole('alert')).toContainText('energy is in MWh and p in MW, and a chart has one axis')
  await expect(region(page, 'Energy').locator('figure')).toHaveCount(2)
  await more(page, 'Energy', 'Without its line')
  await expect(region(page, 'Energy').getByRole('alert')).toHaveCount(0)
})
