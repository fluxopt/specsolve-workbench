import { expect, test, type APIRequestContext, type Locator, type Page } from '@playwright/test'

import { column } from './columns'

/** An equation as what goes in above zero and what goes out below it, and any chart as the change from one scenario. */
test.use({ baseURL: 'http://localhost:8766' })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

type Row = Record<string, string | number>
const rowsOf = async (request: APIRequestContext, tile: object): Promise<Row[]> =>
  (await (await request.post('/api/tile', { data: { tile: { title: 't', mark: 'table', ...tile } } })).json()).rows
const legend = (page: Page) => page.getByRole('list', { name: 'term' }).getByRole('listitem')
const colourOf = (some: Locator) => some.locator('.dot').evaluate((dot) => getComputedStyle(dot).backgroundColor)
const change = (page: Page) => page.getByRole('button', { name: 'Change from base' })
const tip = (page: Page) => page.getByRole('status')
/** Every filled shape of the first chart: its colour, and how far up and down it goes. */
const shapes = (page: Page) =>
  page.locator('main figure').first().locator('svg path[fill]:not([fill="none"]), svg rect[fill]').evaluateAll((all) =>
    all.map((one) => ({ fill: getComputedStyle(one).fill, ...one.getBoundingClientRect().toJSON() }) as { fill: string; top: number; bottom: number; width: number; height: number }).filter((one) => one.height > 0.5 && one.width > 2),
  )
/** Where zero is on the first chart. */
const zero = async (page: Page) => {
  const box = (await page.locator('main figure').first().locator('svg text').filter({ hasText: /^0$/ }).first().boundingBox())!
  return box.y + box.height / 2
}

test('a balance is supply above zero and use below it, in the colours that both have elsewhere', async ({ page }) => {
  await page.goto('/#/explore?show=p&case=base')
  const gas = await colourOf(page.getByRole('list', { name: 'tech' }).getByRole('listitem').filter({ hasText: 'gas' }))
  await page.getByRole('region', { name: 'Balances' }).getByRole('link', { name: /^balance/ }).click()
  await expect(page.locator('main')).toContainText('What goes in is above zero, and what goes out is below it.')
  await expect(legend(page)).toHaveText(['solar', 'wind', 'hydro', 'gas', 'discharge', 'charge', 'shed', 'load'])
  expect(await colourOf(legend(page).filter({ hasText: 'gas' })), 'gas has one colour').toBe(gas)
  const grey = (await colourOf(legend(page).filter({ hasText: 'load' }))).match(/\d+/g)!.map(Number)
  expect(Math.max(...grey) - Math.min(...grey), 'what is given has no colour of its own').toBeLessThan(12)
  const [load, foot, all] = [await colourOf(legend(page).filter({ hasText: 'load' })), await zero(page), await shapes(page)]
  const [below, above] = [all.filter((one) => one.fill === load), all.filter((one) => one.fill === gas)]
  expect([below.length > 0, above.length > 0]).toEqual([true, true])
  expect(Math.min(...below.map((one) => one.top)), 'the load is below zero').toBeGreaterThan(foot - 2)
  expect(Math.max(...above.map((one) => one.bottom)), 'gas is above it').toBeLessThan(foot + 2)
  const [low, high] = [Math.max(...all.map((one) => one.bottom)) - foot, foot - Math.min(...all.map((one) => one.top))]
  expect(low / high, 'and one side is as high as the other').toBeCloseTo(1, 1)
  await page.getByRole('button', { name: 'Change from dear_gas' }).click()
  await expect(page.locator('main'), 'below zero is another thing in a change').toContainText('Below it, less goes in or more goes out.')
})

test('a bar of a balance says each of its terms with its sign, and that they come to nothing is not said', async ({ page, request }) => {
  await page.goto('/#/explore?show=terms.balance&mark=bar&x=bus&color=term&over.snapshot=sum&case=base')
  const rows = await rowsOf(request, { show: 'terms.balance', x: 'bus', color: 'term', over: { snapshot: 'sum' }, at: { scenario: 'base' } })
  const box = (await page.locator('main figure').first().locator('svg').first().boundingBox())!
  await page.mouse.move(box.x + box.width * 0.3, (await zero(page)) - 20)
  await expect(tip(page)).toBeVisible()
  await page.waitForTimeout(150)
  const said = (await tip(page).getAttribute('aria-label'))!
  const bus = [...new Set(rows.map((row) => String(row.bus)))].find((one) => said.includes(one))!
  for (const row of rows.filter((one) => one.bus === bus && Math.abs(one.value as number) > 1))
    expect(said, `${row.term} of ${bus}`).toContain(Math.round(Math.abs(row.value as number)).toLocaleString('en'))
  expect(said, 'a total of them all is no news').not.toContain('together')
})

test('a button draws how far each case is from the first, and again what each has', async ({ page, request }) => {
  await page.goto('/#/explore?show=dual(balance)%20/%20hours&mark=bar&x=bus&color=scenario&over.snapshot=mean&case=base&case=dear_gas')
  await expect(page.locator('main figure')).toHaveCount(1)
  await expect(change(page)).toHaveAttribute('aria-pressed', 'false')
  await change(page).click()
  await expect(change(page)).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('main')).toContainText('Shown is the change from base.')
  await expect(column(page, 'scenario'), 'one case is left, so nothing tells it from another').toHaveCount(0)
  await expect(page.locator('main figure svg').first(), 'the axis says so too').toContainText('change, EUR/MWh')
  const prices = async (scenario: string) => rowsOf(request, { show: 'dual(balance) / hours', x: 'bus', over: { snapshot: 'mean' }, at: { scenario } })
  const [before, after] = [await prices('base'), await prices('dear_gas')]
  const box = (await page.locator('main figure').first().locator('svg').first().boundingBox())!
  await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.6)
  await expect(tip(page)).toBeVisible()
  await page.waitForTimeout(150)
  const said = (await tip(page).getAttribute('aria-label'))!
  const of = (rows: Row[]) => rows.find((row) => said.includes(String(row.bus)))!.value as number
  expect(Number(/\+([\d.]+)/.exec(said)![1]), 'more has a plus').toBeCloseTo(of(after) - of(before), 1)
  await page.reload()
  await expect(change(page), 'the address has it').toHaveAttribute('aria-pressed', 'true')
  await change(page).click()
  await expect(page.locator('main')).not.toContainText('Shown is the change')
  await expect(page.locator('main figure svg').first()).not.toContainText('change')
})

test('one case alone is compared with the first of the others, and with none that is not there', async ({ page }) => {
  await page.goto('/#/explore?show=dual.balance&case=dear_gas')
  await change(page).click()
  await expect(page.locator('main')).toContainText('Shown is the change from base.')
  await expect(page.locator('main figure')).toHaveCount(1)
  await page.getByRole('region', { name: 'Variables' }).getByRole('link', { name: /^p/ }).first().click()
  await expect(page.locator('main'), 'the next quantity is compared with it too').toContainText('Nothing here differs from base.')
  await page.goto('/#/explore?show=p&case=dear_gas&against=nope')
  await expect(change(page)).toHaveAttribute('aria-pressed', 'false')
  await page.goto('/#/explore?show=p&case=base&against=base')
  await expect(page.getByRole('button', { name: 'Change from dear_gas' }), 'nor is a case compared with itself').toHaveAttribute('aria-pressed', 'false')
})

test('what an entry is used by names each rule once', async ({ page }) => {
  await page.goto('/#/explore?show=p&case=base')
  await expect(page.getByRole('heading', { name: 'Used by' }).locator('..').getByRole('link', { name: 'balance', exact: true })).toHaveCount(1)
})

test('a map of a change is grey where nothing changes, and says more and less in two colours', async ({ page }) => {
  await page.goto('/#/explore?show=dual.balance&mark=map&x=bus&over.snapshot=mean&case=dear_gas&against=base')
  await expect(page.locator('main .scale i.around')).toBeVisible()
  const ends = (await page.locator('main .scale').first().innerText()).match(/[-\u2212+]?[\d.]+/g)!.map((one) => Number(one.replace('\u2212', '-')))
  expect(ends[0], 'nothing is in the middle').toBeCloseTo(-ends[1]!, 5)
  await page.goto('/#/explore?show=dual.balance&mark=map&x=bus&over.snapshot=mean&case=dear_gas')
  await expect(page.locator('main .scale i')).toBeVisible()
  await expect(page.locator('main .scale i.around'), 'prices alone go from the lowest to the highest').toHaveCount(0)
})

test('a change goes on a dashboard, where it is still one, and its file says against what', async ({ page, request }) => {
  await page.goto('/#/explore?show=dual.balance&mark=bar&x=bus&over.snapshot=mean&case=dear_gas&against=base')
  await expect(page.locator('main')).toContainText('Shown is the change from base.')
  await page.getByRole('button', { name: 'Add to dashboard' }).click()
  await page.getByLabel('Title of a new dashboard').fill('Held against')
  await page.getByRole('button', { name: 'Create' }).click()
  await expect(page).toHaveURL(/dashboards\/held-against/)
  await expect(page.locator('.tile')).toContainText('Shown is the change from base.')
  const { tiles } = await (await request.get('/api/dashboards/held-against')).json()
  expect(tiles.map((one: { against: string; title: string }) => [one.against, /, change from base$/.test(one.title)])).toEqual([['base', true]])
})

test.describe('a pathway', () => {
  test.use({ baseURL: 'http://localhost:8765' })
  test('what goes up in one hour and down in another is on its own side of zero in each', async ({ page, request }) => {
    const at = { year: 2045, day: 'winter', scenario: 'carbon_cap' }
    const rows = await rowsOf(request, { show: 'p', x: 'hour', color: 'generator', at, against: 'base' })
    const crossing = [...new Set(rows.map((row) => row.generator))].filter((one) => {
      const some = rows.filter((row) => row.generator === one).map((row) => row.value as number)
      return Math.min(...some) < -0.01 && Math.max(...some) > 0.01
    })
    expect(crossing.length, 'one of them does both').toBeGreaterThan(0)
    await page.goto('/#/explore?show=p&mark=area&x=hour&color=generator&at.year=2045&at.day=winter&case=carbon_cap&against=base')
    await expect(page.locator('main')).toContainText('Shown is the change from base.')
    const foot = await zero(page)
    const all = (await shapes(page)).filter((one) => one.width > 100)
    expect(all.filter((one) => one.top < foot - 2 && one.bottom > foot + 2), 'no area crosses zero').toEqual([])
    const hue = await colourOf(page.getByRole('list', { name: 'generator' }).getByRole('listitem').filter({ hasText: String(crossing[0]) }))
    expect(all.filter((one) => one.fill === hue).length, `${crossing[0]} has an area on either side`).toBe(2)
    const box = (await page.locator('main figure .zoom, main figure svg').first().boundingBox())!
    await page.mouse.move(box.x + box.width / 2, foot - 5)
    await expect(tip(page)).toBeVisible()
    await page.waitForTimeout(150)
    const said = (await tip(page).getAttribute('aria-label'))!
    for (const one of ['solar', 'wind', 'gas']) expect(said.split(one).length - 1, `${one} is said once, though it has two halves: ${said}`).toBe(1)
  })
  test('cases that are what the first is are said so once', async ({ page }) => {
    await page.goto('/#/explore?show=load&case=carbon_cap&case=cheap_solar&against=base')
    await expect(page.locator('main')).toContainText('carbon_cap and cheap_solar do not differ from base here.')
    await expect(page.locator('main')).not.toContainText('have the same numbers here')
  })
})
