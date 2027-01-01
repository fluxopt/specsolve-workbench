/** What a change makes of the dashboards: each chart that is written otherwise, as it was beside what it is. Each test has a draft of its own. */
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

test.use({ baseURL: 'http://localhost:8768', viewport: { width: 1280, height: 1000 } })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

const region = (page: Page, name: string) => page.getByRole('region', { name, exact: true })
const shows = (page: Page) => region(page, 'What it shows')
const side = (page: Page, tile: string, name: 'Before' | 'Now') => region(page, tile).getByRole('group', { name, exact: true })

/** A draft, with a way to rewrite its files as an agent would. */
async function drafted(request: APIRequestContext, name: string) {
  const answer = await request.post('/api/drafts', { data: { name, about: 'to be reviewed' } })
  expect(answer.ok()).toBe(true)
  const { path } = (await answer.json()) as { path: string }
  return (file: string, change: (text: string) => string) => {
    const before = readFileSync(join(path, file), 'utf8')
    const after = change(before)
    expect(after, `${file} is another one`).not.toBe(before)
    writeFileSync(join(path, file), after)
  }
}
const review = (page: Page, name: string) => page.goto(`/drafts/${name}/#/review?case=base&case=cheap_solar`)

const OUTPUT = `  - title: A winter day
    show: p
    mark: area
    at: {year: 2045, day: winter}
    x: hour
    color: generator
    facet: scenario
`

test('a changed chart is drawn as it was beside what it is, and the text is one click away', async ({ page, request }) => {
  const write = await drafted(request, 'charts')
  write('dashboards/pathway.yaml', (text) => {
    const [before, bill] = text.split('  - title: Fuel bill')
    const after = bill!.slice(bill!.indexOf('  - title: '))
    return before!.replace('show: total\n    mark: bar', 'show: total\n    mark: area') + after + OUTPUT
  })
  await review(page, 'charts')
  await expect(region(page, 'What it does')).toContainText('every result stays as it is')
  await expect(shows(page).getByRole('heading', { level: 4 })).toHaveText(['Standing capacity changed: mark', 'A winter day new', 'Fuel bill removed'])
  for (const [name, areas] of [['Before', 0], ['Now', 2 * 3]] as const) {
    await expect(side(page, 'Standing capacity', name)).toContainText(name)
    await expect(side(page, 'Standing capacity', name).locator('.legend li')).toHaveText(['solar', 'wind', 'gas'])
    await expect(side(page, 'Standing capacity', name).locator('figure')).toHaveCount(2)
    await expect(side(page, 'Standing capacity', name).locator('figure path[stroke="var(--bg)"][stroke-width="1.5"]'), 'an area each, where there were bars').toHaveCount(areas)
  }
  const [was, now] = [(await side(page, 'Standing capacity', 'Before').boundingBox())!, (await side(page, 'Standing capacity', 'Now').boundingBox())!]
  expect([was.y, was.width]).toEqual([now.y, now.width])
  expect(now.x).toBeGreaterThan(was.x + was.width)
  await expect(side(page, 'A winter day', 'Now').locator('figure')).toHaveCount(2)
  await expect(side(page, 'A winter day', 'Before')).toHaveCount(0)
  await expect(side(page, 'Fuel bill', 'Before').locator('figure')).toBeVisible()
  await expect(shows(page)).toContainText('3 other tiles are as they were.')

  const text = region(page, 'What it writes').getByText('-    mark: bar')
  await expect(text).toBeHidden()
  await region(page, 'What it writes').getByText('dashboards/pathway.yaml').click()
  await expect(text).toBeVisible()

  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(async () => (await side(page, 'Standing capacity', 'Now').boundingBox())!.y, 'on a phone they are under each other').toBeGreaterThan((await side(page, 'Standing capacity', 'Before').boundingBox())!.y + 100)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)

  await shows(page).getByRole('link', { name: 'Open the dashboard' }).click()
  await expect(page).toHaveURL(/charts\/#\/dashboards\/pathway/)
})

test('a view that is another query changes the charts of it, on each dashboard that has one', async ({ page, request }) => {
  const write = await drafted(request, 'queries')
  write('views/power_price.sql', (text) => text.replace('balance.value / weight.value', '2 * balance.value / weight.value'))
  write('dashboards/pathway.yaml', (text) => text.replace('title: Pathway', 'title: The way').replace('title: Emissions', 'title: CO2'))
  await review(page, 'queries')
  const dashboards = shows(page).getByRole('group', { name: 'Dashboard' })
  await expect(dashboards.getByRole('button')).toHaveText(['Dispatch', 'The way'])
  await expect(shows(page).getByRole('heading', { level: 4 })).toHaveText(['Power price changed: views/power_price.sql'])
  await expect(side(page, 'Power price', 'Now').locator('figure')).toBeVisible()
  await dashboards.getByRole('button', { name: 'The way' }).click()
  await expect(shows(page).getByRole('heading', { level: 3 })).toHaveText('The way changed: title')
  await expect(side(page, 'CO2', 'Before')).toContainText('Before Emissions')
  await expect(side(page, 'CO2', 'Now')).toContainText('Now CO2')
  await expect(page).toHaveURL(/dashboard=pathway/)
})

test('each side is over the results of its time, and says so', async ({ page, request }) => {
  const write = await drafted(request, 'results')
  write('data/scenario.csv', (text) => text.replace('cheap_solar,reference,0.6', 'cheap_solar,reference,0.2'))
  await review(page, 'results')
  await region(page, 'What it does').getByRole('button', { name: 'Solve cheap_solar' }).click()
  await expect(region(page, 'What it does')).toContainText('What differs', { timeout: 60_000 })
  await expect(shows(page), 'the dashboards are as they were').toHaveCount(0)
  write('dashboards/pathway.yaml', (text) => text.replace('unit: MW', 'unit: megawatts'))
  await page.reload()
  await expect(shows(page)).toContainText('Before is over the results as they were, and now over those as they are.')
  const { tiles } = await (await request.get('/drafts/results/api/changes/main/pathway?scenario=cheap_solar')).json()
  const solar = (rows: { generator: string; value: number }[]) => rows.filter((row) => row.generator === 'solar').reduce((all, row) => all + row.value, 0)
  expect(solar(tiles[0].now.rows), 'the cheaper, the more').toBeGreaterThan(solar(tiles[0].before.rows))
  const ends = (name: 'Before' | 'Now') => side(page, 'Standing capacity', name).locator('figure').last().locator('text').allTextContents()
  expect(await ends('Now'), 'the panel of the other case').toContain('megawatts')
  expect(await ends('Before')).toContain('MW')
})

test('tiles that only moved are not drawn again', async ({ page, request }) => {
  const write = await drafted(request, 'places')
  write('dashboards/pathway.yaml', (text) => text.replace('title: Emissions\n', 'title: Emissions\n    place: {width: 12}\n'))
  await review(page, 'places')
  await expect(shows(page)).toContainText('Every tile is as it was, 1 of them in another place.')
  await expect(shows(page).locator('figure')).toHaveCount(0)
})

test('what could not be read before is said, and the dashboard is drawn as it is', async ({ page, request }) => {
  await drafted(request, 'unread')
  await page.route('**/api/changes?*', (route) => route.fulfill({ json: { commit: 'abc', branch: true, files: [{ path: 'dashboards/pathway.yaml', state: 'changed', diff: [], more: 0 }], cases: [], dashboards: ['pathway'] } }))
  await page.route('**/api/changes/*/pathway?*', async (route) => {
    const dashboard = await (await request.get('/drafts/unread/api/dashboards/pathway?scenario=base')).json()
    await route.fulfill({ json: { title: 'Pathway', keys: [], tiles: dashboard.tiles.map((now: object) => ({ keys: [], before: null, now })), same: 0, moved: 0, labels: dashboard.labels, other_results: false, unread: 'dashboards/pathway.yaml: tiles.0.shows: Extra inputs are not permitted' } })
  })
  await review(page, 'unread')
  await expect(shows(page).getByRole('alert')).toContainText('tiles.0.shows')
  await expect(shows(page)).toContainText('So nobody can say what dashboards/pathway.yaml drew before.')
  await expect(shows(page).getByRole('group', { name: 'Now' })).toHaveCount(5)
})
