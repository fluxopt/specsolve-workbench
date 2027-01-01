import { expect, test, type Page } from '@playwright/test'

import { column, list, open, put, row, step as stepIn, values } from './columns'
import { line, pick, which } from './solve'

/** A model of real size: 8,760 hours in ten regions. */
test.use({ baseURL: 'http://localhost:8766' })

test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

const steps = (page: Page) => column(page, 'snapshot')
const step = (page: Page, every: string) => stepIn(page, 'snapshot', every)
const draw = (page: Page, words: string) => put(page, 'snapshot', 'Aggregate snapshot', words)
/** Drag over the first chart, from one share of its width to another. */
async function drag(page: Page, from: number, to: number) {
  const box = (await page.locator('.zoom').first().boundingBox())!
  await page.mouse.move(box.x + box.width * from, box.y + box.height / 2)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width * to, box.y + box.height / 2, { steps: 4 })
  await page.mouse.up()
}

test('a year opens as a chart of its days, and says so', async ({ page }) => {
  await page.goto('/#/explore')
  await expect(page.locator('main figure')).toHaveCount(2)
  await expect(steps(page)).toContainText('daily average')
  await expect(page.locator('main')).toContainText('Added up over bus (10), then the average over each day.')
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('a drag looks closer in finer steps, Back undoes it, and a button shows all again', async ({ page }) => {
  await page.goto('/#/explore?show=load&case=base')
  await expect(steps(page)).toContainText('daily average')
  await drag(page, 0.45, 0.5)
  await expect(steps(page), 'three weeks have room for every hour').toContainText(/all \d{3}/)
  await expect(page).toHaveURL(/range.snapshot=2030-0\d-\d\d&range.snapshot=2030-0\d-\d\d&/)
  await expect(page.locator('main')).toContainText(/At snapshot 2030-0\d-\d\d to 2030-0\d-\d\d\./)
  await page.goBack()
  await expect(steps(page)).toContainText('daily average')
  await page.goForward()
  await expect(steps(page)).toContainText(/only 2030-0\d-\d\d to 2030-0\d-\d\d/)
  await page.getByRole('button', { name: 'Show all of snapshot' }).click()
  await expect(page).not.toHaveURL(/range/)
})

test('a range is typed too, and cuts the next quantity alike', async ({ page }) => {
  await page.goto('/#/explore?show=load&case=base')
  await open(page, 'snapshot')
  await page.getByLabel('snapshot, from').fill('2030-06-01')
  await expect(page).toHaveURL(/range.snapshot=2030-06-01&range.snapshot=2030-12-31/)
  await page.getByLabel('snapshot, to').fill('2030-06-02')
  await expect(page.locator('main')).toContainText('At snapshot 2030-06-01 to 2030-06-02.')
  await page.keyboard.press('Escape')
  await page.getByRole('region', { name: 'Variables' }).getByRole('link', { name: /^shed/ }).click()
  await expect(page.getByRole('heading', { name: 'shed', level: 1 })).toBeVisible()
  await expect(page.locator('main')).toContainText('At snapshot 2030-06-01 to 2030-06-02.')
})

test('power added up over time is energy, and an average is still power', async ({ page }) => {
  await page.goto('/#/explore?show=p&case=base')
  const unit = page.locator('main figure svg text').filter({ hasText: /^MWh?$/ })
  await expect(unit).toHaveText('MW')
  await step(page, 'month')
  await draw(page, 'Sum')
  await expect(steps(page)).toContainText('monthly sum')
  await expect(unit).toHaveText('MWh')
  await expect(page.locator('main')).toContainText('So MW become MWh.')
  await draw(page, 'Highest')
  await expect(unit).toHaveText('MW')
  await expect(page.getByRole('button', { name: 'Area', exact: true }), 'peaks are at other times, so they do not stack').toHaveCount(0)
})

test('the menu says what is usual and why, and the page what makes a sum doubtful', async ({ page }) => {
  await page.goto('/#/explore?show=level&case=base')
  await step(page, 'week')
  await draw(page, 'Sum')
  await expect(page.locator('.note.warning').first()).toHaveText('level is a stock along snapshot, so its average over snapshot is usually what is meant, and not a sum.')
  await open(page, 'snapshot')
  const aggregate = row(page, 'Aggregate snapshot')
  await expect(aggregate.locator('.odd')).toHaveText('A sum is unusual here: a stock along snapshot, so an average is usually meant.')
  await row(page, 'snapshot as').getByRole('button', { name: 'Not on the chart' }).click()
  await expect(aggregate.getByRole('button', { name: 'Average usual' })).toHaveAttribute('aria-current', 'true')
  await expect(aggregate).toContainText('Average is usual: a stock along snapshot.')
  await expect(aggregate.locator('.odd')).toHaveCount(0)
})

test('steps too fine to draw are named, and cannot be taken before a closer look', async ({ page }) => {
  await page.goto('/#/explore?show=p&mark=line&x=snapshot&color=bus&facet=tech&at.scenario=base&case=base')
  const all = page.getByLabel('Steps of snapshot').locator('option[value="1"]')
  await open(page, 'snapshot')
  await expect(all).toHaveText('nothing, all 8,760 (too many to draw)')
  await expect(all).toHaveAttribute('disabled', '')
  await page.keyboard.press('Escape')
  await drag(page, 0.4, 0.43)
  await open(page, 'snapshot')
  await expect(all, 'ten days of forty lines').not.toHaveAttribute('disabled')
})

test('one hour of 8,760 is looked at alone, and all of them again', async ({ page }) => {
  await page.goto('/#/explore?show=p&case=base&case=dear_gas')
  await open(page, 'snapshot')
  const one = page.getByLabel('Only one snapshot')
  await expect(one.locator('option:not([hidden])')).toHaveCount(8760)
  await one.focus()
  await one.selectOption('2030-06-01T14:00:00')
  await expect(page.locator('.pop').getByRole('group'), 'one alone has nothing else to decide').toHaveCount(1)
  await expect(one, 'and the arrow keys go on from it').toBeFocused()
  await page.keyboard.press('Escape')
  await expect(column(page, 'snapshot')).toContainText('2030-06-01')
  await expect(page).toHaveURL(/at.snapshot=2030-06-01T14/)
  await column(page, 'snapshot').getByRole('button', { name: 'Next snapshot' }).click()
  await expect(page).toHaveURL(/at.snapshot=2030-06-01T15/)
  await open(page, 'snapshot')
  await page.locator('.pop').getByRole('button', { name: 'All 8,760' }).click()
  await expect(row(page, 'snapshot as').getByRole('button', { name: 'Not on the chart' })).toHaveAttribute('aria-current', 'true')
  await expect(column(page, 'snapshot')).toContainText('sum of all')
})

test('the chart that was asked for is back once a shorter range leaves nothing to aggregate', async ({ page }) => {
  await page.goto('/#/explore?show=p&mark=area&x=snapshot&color=tech&facet=scenario&over.bus=sum&case=base&case=dear_gas')
  const mark = (name: string) => page.getByRole('group', { name: 'Draw as' }).getByRole('button', { name, exact: true })
  await draw(page, 'Highest')
  await expect(mark('Line'), 'peaks do not stack').toHaveAttribute('aria-pressed', 'true')
  await open(page, 'snapshot')
  await page.getByLabel('snapshot, to').fill('2030-01-03')
  await expect(steps(page)).toContainText('all 72')
  await expect(mark('Area')).toHaveAttribute('aria-pressed', 'true')
  await expect(row(page, 'Aggregate snapshot').getByRole('button')).toHaveCount(0)
})

test('few that are left out are named, and not the many that are drawn', async ({ page }) => {
  await page.goto('/#/explore?show=p&case=base&case=dear_gas')
  await open(page, 'bus')
  await list(page)
  await values(page).getByText('Bode', { exact: true }).click()
  await expect(page.locator('.pop').getByRole('button', { name: /^Values of bus/ })).toHaveText('9 of 10: all but Bode')
  await expect(steps(page).locator('..')).toContainText('sum of 9')
  await expect(page.locator('main')).toContainText('Added up over bus (9 of 10)')
})

test('some of many regions are found by typing, and the list is the same for 200', async ({ page }) => {
  const names = Array.from({ length: 200 }, (_, at) => `region ${at + 1}`)
  await page.route('**/api/entries', async (route) => {
    const response = await route.fetch()
    const body = (await response.json()) as { dimensions: { name: string; labels: string[] }[] }
    const bus = body.dimensions.find((dim) => dim.name === 'bus')!
    bus.labels = [...bus.labels, ...names]
    await route.fulfill({ response, json: body })
  })
  await page.goto('/#/explore?show=p&case=base&case=dear_gas')
  await open(page, 'bus')
  await list(page)
  await expect(page.getByLabel('Find values')).toBeFocused()
  await page.keyboard.type('region 12')
  await expect(values(page).getByRole('checkbox')).toHaveCount(12)
  await expect(values(page)).toContainText('All 11 found')
  await values(page).getByRole('button', { name: /^only these/ }).click()
  await expect(page.locator('.pop').getByRole('button', { name: /^Values of bus/ })).toHaveText('11 of 210: region 12, region 120, region 121 and 8 more')
  await expect(page).toHaveURL(/keep.bus=region%2012&|keep.bus=region\+12&/)
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})

test('a closer look goes on a dashboard as it is on screen', async ({ page, request }) => {
  await page.goto('/#/explore?show=load&range.snapshot=2030-06-01&range.snapshot=2030-08-31&every.snapshot=week&over.snapshot=max&mark=line&x=snapshot&color=scenario&over.bus=sum&case=base&case=dear_gas')
  await page.getByRole('button', { name: 'Add to dashboard' }).click()
  await page.getByLabel('Title of a new dashboard').fill('Summer')
  await page.getByRole('button', { name: 'Create' }).click()
  await expect(page).toHaveURL(/#\/dashboards\/summer/)
  await expect(page.locator('main')).toContainText('Added up over bus (10), then the highest over each week. At snapshot 2030-06-01 to 2030-08-31.')
  const { tiles } = await (await request.get('/api/dashboards/summer')).json()
  expect([tiles[0].range, tiles[0].every, tiles[0].over, tiles[0].unit], 'a unit that is worked out is not written down').toEqual([
    { snapshot: ['2030-06-01', '2030-08-31'] }, { snapshot: 'week' }, { bus: 'sum', snapshot: 'max' }, '',
  ]) // prettier-ignore
  await page.getByRole('region', { name: 'Demand to be met, in MW' }).getByRole('button', { name: 'Open' }).click()
  await expect(steps(page)).toContainText('weekly highest')
})

test('every quantity of a year opens within the limit of what is drawn', async ({ page, request }) => {
  const { entries } = (await (await request.get('/api/entries')).json()) as { entries: { table: string }[] }
  expect(entries.length).toBeGreaterThan(10)
  await page.goto('/')
  for (const { table } of entries) {
    await page.goto(`/#/explore?show=${table}`)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(table.split('.')[1]!)
    await expect(page.locator('main figure').first(), table).toBeVisible()
    await expect(page.getByRole('alert'), table).toHaveCount(0)
  }
})

test('a week of a year is solved by its first and its last day, and is called by them', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Solve…' }).click()
  const dialog = page.getByRole('dialog')
  await pick(page, 'scenario', 'base')
  await which(page, 'snapshot')
  await line(page, 'snapshot').getByLabel('to', { exact: true }).fill('2030-01-07')
  await expect(line(page, 'snapshot')).toContainText('168 of 8,760, solved as if nothing came before or after.')
  await page.keyboard.press('Escape')
  await expect(line(page, 'snapshot')).toContainText('2030-01-01 to 2030-01-07')
  await dialog.getByRole('button', { name: 'Solve', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Compare base snapshot=2030-01-01..2030-01-07', exact: true })).toHaveAttribute('aria-pressed', 'true', { timeout: 60_000 })
})
