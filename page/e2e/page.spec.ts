import { expect, test, type Page } from '@playwright/test'

import { column, feature, list, open, pull, put, row, select, values } from './columns'

/** Every test fails on an error the page logs, whatever else it looks at. */
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
  page.on('console', (message) => {
    if (message.type() === 'error') expect.soft(message.text(), 'an error in the console').toBe('')
  })
})

const region = (page: Page, name: string) => page.getByRole('region', { name, exact: true })
const tab = (page: Page, name: string) => page.getByRole('navigation', { name: 'Pages' }).getByRole('link', { name, exact: true })
const tick = (page: Page, name: string) => page.getByRole('button', { name: `Compare ${name}`, exact: true })
const lines = (page: Page, hue: string) => page.locator(`main svg path[stroke="var(--${hue})"]`)
/** The refusal of a request is an answer here, which the browser logs as an error of its own. */
const expectRefusal = (page: Page) => page.removeAllListeners('console')

test('a quantity is found, and turned by moving its dimensions', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('main figure').first()).toBeVisible()
  await page.keyboard.press('Control+k')
  await page.keyboard.type('standing')
  await expect(region(page, 'Decisions').getByRole('link')).toHaveCount(1)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'total', level: 1 })).toBeVisible()
  await expect(column(page, 'scenario')).toContainText('Panels')
  await expect(page.locator('main figure')).toHaveCount(2)
  await put(page, 'generator', 'generator as', 'Not on the chart')
  await expect(column(page, 'generator')).toContainText('sum of all')
  await expect(page.getByRole('button', { name: 'Area', exact: true }), 'nothing is left to stack').toHaveCount(0)
  await put(page, 'scenario', 'scenario as', 'Colour')
  await expect(page.locator('main figure')).toHaveCount(1)
  await expect(page).toHaveURL(/color=scenario.*over.generator=sum/)
  await page.reload()
  await expect(column(page, 'scenario'), 'the address has the whole view').toContainText('Colour')
  await page.goBack()
  await expect(column(page, 'scenario'), 'Back undoes one move').toContainText('Panels')
})

/** What every card says under the name of its column. */
const cards = async (page: Page) =>
  Object.fromEntries(await page.locator('.column[data-dim]').evaluateAll((all) => all.map((one) => [(one as HTMLElement).dataset.dim!, (one as HTMLElement).innerText.replace(/\s+/g, ' ').replace(/^\S+ | [×‹›]/g, '')])))
const COLOURED = '/#/explore?show=p&mark=area&x=hour&color=generator&facet=scenario&at.year=2045&over.day=mean&case=base&case=carbon_cap'

test('a feature is pulled to another column, and nothing but the two of them changes', async ({ page }) => {
  await page.goto(COLOURED)
  await expect(page.locator('main figure')).toHaveCount(2)
  const before = await cards(page)
  expect(before).toEqual({ year: '2045', day: 'average of all', generator: 'Colour', hour: 'X axis', scenario: 'Panels' })
  const after = { ...before, year: 'Colour', generator: 'sum of all' }
  await pull(page, feature(page, 'generator'), column(page, 'year'), async () => {
    await expect(page.locator('.column.next'), 'both say what they are about to be').toHaveCount(2)
    expect(await cards(page)).toEqual(after)
    await expect(page, 'and nothing is done yet').toHaveURL(/color=generator/)
  })
  await expect(page).toHaveURL(/color=year.*over.generator=sum/)
  expect(await cards(page), 'all that the technologies put out is still there').toEqual(after)
  await pull(page, feature(page, 'year'), column(page, 'generator'))
  await expect(page).toHaveURL(/color=generator/)
  expect(await cards(page), 'the year is the one it was before').toEqual(before)
})

test('once a feature is let go, the cards never show again what was there before', async ({ page }) => {
  await page.goto(COLOURED)
  await expect(page.locator('main figure')).toHaveCount(2)
  await pull(page, feature(page, 'generator'), column(page, 'year'), async () => {
    await expect(page.locator('.column.next')).toHaveCount(2)
    await page.evaluate(() => {
      const card = document.querySelector<HTMLElement>('[data-dim=generator]')!
      const seen: string[] = []
      new MutationObserver(() => seen.push(card.innerText)).observe(card, { subtree: true, childList: true, characterData: true, attributes: true })
      Object.assign(window, { seen })
    })
  })
  await expect(page).toHaveURL(/color=year/)
  await page.waitForTimeout(300)
  const seen = await page.evaluate(() => (window as unknown as { seen: string[] }).seen)
  expect(seen.length, 'the preview ended').toBeGreaterThan(0)
  expect(seen.filter((one) => one.includes('Colour'))).toEqual([])
  const flashes = () => document.getAnimations().filter(({ effect }) => (effect as KeyframeEffect).target?.closest('.column')).length
  expect(await page.evaluate(flashes), 'nor is it pointed out what was seen already').toBe(0)
})

test('a pull that is given up, or ends beside the columns, does nothing', async ({ page }) => {
  await page.goto(COLOURED)
  await expect(page.locator('main figure')).toHaveCount(2)
  const [url, before] = [page.url(), await cards(page)]
  await pull(page, feature(page, 'generator'), column(page, 'year'), () => page.keyboard.press('Escape'))
  await pull(page, feature(page, 'generator'), page.getByRole('heading', { level: 1 }))
  await pull(page, column(page, 'year'), column(page, 'day'))
  expect([page.url(), await cards(page)]).toEqual([url, before])
  await expect(page.locator('.pop'), 'nor does it open a menu').toHaveCount(0)
})

test('a press that ended elsewhere pulls nothing when the pointer is back', async ({ page }) => {
  await page.goto(COLOURED)
  await expect(page.locator('main figure')).toHaveCount(2)
  const [url, before] = [page.url(), await cards(page)]
  const { x, y, height } = (await column(page, 'year').boundingBox())!
  await page.mouse.move(x + 2, y + height / 2)
  await page.mouse.down()
  await page.mouse.move(x - 30, y + height / 2)
  await page.mouse.up()
  const over = (await column(page, 'generator').boundingBox())!
  await page.mouse.move(over.x + over.width / 2, over.y + 8, { steps: 4 })
  expect(await cards(page)).toEqual(before)
  await page.mouse.down()
  await page.mouse.up()
  await expect(page.locator('.pop'), 'a click is a click again').toHaveCount(1)
  await page.keyboard.press('Escape')
  expect([page.url(), await cards(page)]).toEqual([url, before])
})

test('a column gives up its feature, and another one takes it', async ({ page }) => {
  await page.goto(COLOURED)
  await page.getByRole('button', { name: 'Take scenario off the chart' }).click()
  await expect(column(page, 'scenario')).toContainText('base')
  await expect(page.locator('main figure')).toHaveCount(1)
  await expect(page.getByRole('button', { name: 'Take hour off the chart' }), 'something has to run across').toHaveCount(0)
  await pull(page, column(page, 'day'), page.locator('.unused'))
  await expect(column(page, 'day')).toContainText('Panels')
  await expect(page.locator('main figure')).toHaveCount(3)
  await column(page, 'scenario').getByRole('button', { name: 'Next scenario' }).click()
  await expect(column(page, 'scenario')).toContainText('carbon_cap')
  await expect(column(page, 'scenario').getByRole('button', { name: 'Next scenario' }), 'there are two of them').toBeDisabled()
  await page.getByRole('button', { name: 'Take day off the chart' }).click()
  await page.getByRole('button', { name: 'Panels: no column' }).click()
  await expect(page.locator('.pop').getByRole('button', { name: /^hour/ })).toBeDisabled()
  await page.locator('.pop').getByRole('button', { name: /^year/ }).click()
  await expect(page.locator('main figure')).toHaveCount(4)
})

test('the chart that was asked for comes back once it can be drawn', async ({ page }) => {
  await page.goto(COLOURED)
  const mark = (name: string) => page.getByRole('group', { name: 'Draw as' }).getByRole('button', { name, exact: true })
  await expect(mark('Area')).toHaveAttribute('aria-pressed', 'true')
  await put(page, 'day', 'Aggregate day', 'Highest')
  await expect(mark('Line')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('main')).toContainText('Area does not fit: highest and lowest values do not add up.')
  await select(page, 'day', 'summer')
  await expect(mark('Area')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('main')).not.toContainText('does not fit')
})

test('the menu of a column says what else a move changes, and has the keyboard', async ({ page }) => {
  await page.goto(COLOURED)
  const opener = column(page, 'day').getByRole('button', { name: /^day: / })
  await opener.focus()
  await page.keyboard.press('Enter')
  const ways = row(page, 'day as').getByRole('button')
  await expect(ways).toHaveText([/^X axis.*hour: sum of all$/, /^Colour.*generator: sum of all$/, /^Panels.*scenario: base$/, 'Not on the chart'])
  await expect(page.locator('.pop').getByRole('button').first()).toBeFocused()
  await page.keyboard.press('Tab')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(ways.nth(1), 'the menu stays for the next choice').toHaveAttribute('aria-current', 'true')
  await expect(ways.nth(1)).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(column(page, 'day')).toHaveText(/Colour/)
  await expect(opener, 'and is where it was').toBeFocused()
})

test('a row of the menu is there only where it has something to decide', async ({ page }) => {
  await page.goto(COLOURED)
  const rows = page.locator('.pop').getByRole('group')
  const has = async (...names: string[]) => expect(rows).toHaveCount(names.length).then(async () => expect(await rows.evaluateAll((all) => all.map((one) => one.getAttribute('aria-label')))).toEqual(names))
  await column(page, 'year').getByText('year', { exact: true }).click()
  await has('Which year')
  await list(page)
  await values(page).getByText('2040').click()
  await expect(column(page, 'year'), 'two years have to go somewhere').toContainText('sum of 2')
  await has('Which year', 'year as', 'Aggregate year')
  await row(page, 'year as').getByRole('button', { name: /^Colour/ }).click()
  await has('Which year', 'year as')
  await values(page).getByText('2045').click()
  await has('Which year')
  await expect(values(page).getByRole('checkbox', { name: '2040' }), 'one of them is always there').toBeDisabled()
  await values(page).getByText('2030').click()
  await expect(row(page, 'year as').getByRole('button', { name: /^Colour/ }), 'it goes back to where it was').toHaveAttribute('aria-current', 'true')
  await values(page).getByText('All 4').click()
  await expect(page).not.toHaveURL(/keep/)
  await page.keyboard.press('Escape')
  await expect(page.locator('.pop')).toHaveCount(0)
})

test('some values are drawn, the card says which, and gives all of them back', async ({ page }) => {
  await page.goto(COLOURED)
  await open(page, 'generator')
  await list(page)
  await values(page).getByText('gas', { exact: true }).click()
  await page.keyboard.press('Escape')
  await expect(column(page, 'generator')).toContainText('only solar, wind')
  await expect(page.getByRole('region', { name: 'Dimensions' }).getByRole('button', { name: 'wind' }), 'as the list on the left does').toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'Show all of generator' }).click()
  await expect(column(page, 'generator')).not.toContainText('only')
  await expect(page).not.toHaveURL(/keep/)
})

test('cases are ticked in the menu too, and are never put together', async ({ page }) => {
  await page.goto(COLOURED)
  await open(page, 'scenario')
  await expect(row(page, 'scenario as').getByRole('button')).toHaveCount(3)
  await expect(row(page, 'scenario as')).toContainText('Cases are never put together. Choose one alone to take them off the chart.')
  await list(page)
  await values(page).getByText('cheap_solar', { exact: true }).click()
  await expect(tick(page, 'cheap_solar')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('main figure')).toHaveCount(3)
  await page.keyboard.press('Escape')
  await select(page, 'scenario', 'carbon_cap')
  await expect(page.locator('main figure')).toHaveCount(1)
  await expect(column(page, 'scenario')).toContainText('carbon_cap')
  await expect(tick(page, 'base'), 'the others stay ticked, one click away').toHaveAttribute('aria-pressed', 'true')
})

test.describe('by finger', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } })
  test('a feature is pulled, and the page is no wider than the phone', async ({ page }) => {
    await page.goto(COLOURED)
    await expect(page.locator('main figure')).toHaveCount(2)
    const middle = async (of: ReturnType<typeof column>) => (({ x, y, width, height }) => ({ x: x + width / 2, y: y + height / 2 }))((await of.boundingBox())!)
    const [from, to] = [await middle(feature(page, 'generator')), await middle(column(page, 'year'))]
    const touch = await page.context().newCDPSession(page)
    const send = (type: 'touchStart' | 'touchMove' | 'touchEnd', at?: { x: number; y: number }) => touch.send('Input.dispatchTouchEvent', { type, touchPoints: at ? [at] : [] })
    await send('touchStart', from)
    for (const far of [0.3, 0.7, 1]) await send('touchMove', { x: from.x + (to.x - from.x) * far, y: from.y + (to.y - from.y) * far })
    await send('touchEnd')
    await expect(column(page, 'year')).toContainText('Colour')
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  })
})

test('a case keeps its colour when another goes', async ({ page }) => {
  await page.goto('/#/explore?show=emissions&mark=line&x=year&color=scenario&case=base&case=carbon_cap')
  await expect(lines(page, 'blue'), 'base is the first scenario, so it has the first colour').toHaveCount(1)
  await expect(lines(page, 'orange'), 'carbon_cap is the second').toHaveCount(1)
  await tick(page, 'base').click()
  await expect(page).toHaveURL(/case=carbon_cap$/)
  await put(page, 'year', 'year as', 'X axis')
  await expect(tick(page, 'base')).toHaveAttribute('aria-pressed', 'false')
  await expect(tick(page, 'carbon_cap'), 'the last case stays').toBeDisabled()
  await page.goto('/#/boards/pathway?case=carbon_cap')
  await expect(region(page, 'Emissions').locator('path[stroke="var(--orange)"]')).toHaveCount(1)
  await expect(region(page, 'Emissions').locator('path[stroke="var(--blue)"]')).toHaveCount(0)
})

test('a label of a dimension cuts every quantity', async ({ page }) => {
  await page.goto('/#/explore?show=total&mark=table&x=year&color=generator&facet=scenario&case=base&case=carbon_cap')
  await expect(page.locator('main').getByRole('rowheader', { name: 'wind' })).toHaveCount(2)
  await region(page, 'Dimensions').getByRole('button', { name: 'solar' }).click()
  await expect(page.locator('main').getByRole('rowheader', { name: 'wind' })).toHaveCount(0)
  await region(page, 'Decisions').getByRole('link', { name: /^build/ }).click()
  await expect(region(page, 'Dimensions').getByRole('button', { name: 'solar' })).toHaveAttribute('aria-pressed', 'true')
  await region(page, 'Dimensions').getByRole('button', { name: 'Show all' }).click()
  await expect(region(page, 'Dimensions').getByRole('button', { name: 'solar' })).toHaveAttribute('aria-pressed', 'false')
})

test('a tooltip names each case once', async ({ page }) => {
  await page.goto('/#/explore?show=emissions&mark=line&x=year&color=scenario&case=base&case=carbon_cap')
  const plot = page.locator('main figure svg').first()
  await expect(lines(page, 'blue')).toHaveCount(1)
  const box = (await plot.boundingBox())!
  await page.mouse.move(box.x + box.width * 0.66, box.y + box.height / 2)
  const tooltip = page.getByRole('status', { name: /^year 2040/ })
  await expect(tooltip, 'two cases, though their lines run on top of each other').toHaveAccessibleName(/^year 2040\s+(base: [\d,]+ t\s+carbon_cap|carbon_cap: [\d,]+ t\s+base): [\d,]+ t$/)
})

test('levers are tried, compared, and kept as a scenario', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Try levers' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('button', { name: 'Solve' }), 'no lever is moved yet').toBeDisabled()
  await dialog.getByRole('spinbutton', { name: 'solar_cost' }).fill('0.75')
  await dialog.getByRole('button', { name: 'Solve' }).click()
  await expect(tick(page, 'base solar_cost=0.75'), 'its answer joins the chart').toHaveAttribute('aria-pressed', 'true', { timeout: 30_000 })
  await expect(region(page, 'Key figures').getByRole('rowheader', { name: 'base solar_cost=0.75' })).toBeVisible()
  await page.getByRole('button', { name: 'About base solar_cost=0.75' }).click()
  await dialog.getByRole('link', { name: 'Compare with base' }).click()
  await expect(region(page, 'What is asked').getByRole('row', { name: 'solar_cost 1 0.75' })).toBeVisible({ timeout: 30_000 })
  await expect(region(page, 'What is asked').getByText('4 rows differ')).toBeVisible()
  await expect(region(page, 'What comes of it').getByRole('region', { name: 'Quantities' })).toBeVisible()
  await page.getByRole('button', { name: 'About base solar_cost=0.75' }).click()
  await dialog.getByLabel('Name of the scenario').fill('sunny')
  await dialog.getByRole('button', { name: 'Save scenarios/sunny.yaml' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(tick(page, 'sunny'), 'the run is there already').toBeEnabled({ timeout: 30_000 })
  await page.getByRole('button', { name: 'Not committed' }).click()
  await expect(region(page, 'What it writes')).toContainText('+levers: {solar_cost: 0.75}')
})

test('an infeasible case says which constraints exclude a solution', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'About impossible', exact: true }).click()
  await page.getByRole('button', { name: 'Try other levers' }).click()
  await page.getByRole('dialog').getByRole('combobox', { name: 'demand_outlook' }).selectOption('high')
  await page.getByRole('dialog').getByRole('button', { name: 'Solve' }).click()
  const row = page.getByRole('button', { name: /^impossible demand_outlook=high infeasible/ })
  await expect(row).toBeVisible({ timeout: 30_000 })
  await expect(tick(page, 'impossible demand_outlook=high'), 'it has nothing to draw').toBeDisabled()
  await row.click()
  await expect(page.getByRole('dialog')).toContainText('What excludes a solution')
  await expect(page.getByRole('dialog')).toContainText('no_power')
})

test('a menu longer than the screen scrolls beside its button, and its last field stays in reach', async ({ page }) => {
  const boards = Object.fromEntries(Array.from({ length: 60 }, (_, at) => [`board-${at}`, `Board ${at}`]))
  await page.route('**/api/project', async (route) => {
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), dashboards: boards } })
  })
  await page.goto('/#/explore?show=emissions')
  const opener = page.getByRole('button', { name: 'Add to board' })
  await opener.click()
  await expect(page.getByLabel('Title of a new board')).toBeInViewport({ ratio: 1 })
  const [button, menu] = [(await opener.boundingBox())!, (await page.locator('.pop').boundingBox())!]
  expect(menu.y, 'it does not cover its button').toBeGreaterThanOrEqual(button.y + button.height)
  expect(menu.y + menu.height, 'and ends on the screen').toBeLessThanOrEqual(page.viewportSize()!.height)
  await page.getByRole('button', { name: 'Create' }).click({ trial: true })
  await page.getByRole('button', { name: 'Board 59', exact: true }).scrollIntoViewIfNeeded()
  await expect(page.getByRole('button', { name: 'Board 59', exact: true })).toBeInViewport()
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})

test('a chart goes on a new board, which is a file that the review shows', async ({ page }) => {
  await page.goto('/#/explore?show=emissions&mark=line&x=year&color=scenario&case=base&case=carbon_cap')
  await page.getByRole('button', { name: 'Add to board' }).click()
  await page.getByLabel('Title of a new board').fill('For the council')
  await page.getByRole('button', { name: 'Create' }).click()
  await expect(page).toHaveURL(/boards\/for-the-council/)
  await page.getByLabel('Title of CO2 released').fill('Our CO2')
  await expect(page.getByText('Your changes are not in')).toBeVisible()
  await tab(page, 'Explore').click()
  await region(page, 'Decisions').getByRole('link', { name: /^total/ }).click()
  await page.getByRole('button', { name: 'Add to board' }).click()
  await page.getByRole('button', { name: 'For the council' }).click()
  const second = 'Capacity standing after this period’s build, and what the next period inherits'.replace('’', "'")
  await expect(region(page, 'Our CO2'), 'the title that is not saved yet outlives the new tile').toBeVisible()
  await page.getByRole('button', { name: `Move ${second}` }).press('ArrowUp')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Your changes are not in')).toHaveCount(0)
  await region(page, 'Our CO2').hover()
  await region(page, 'Our CO2').getByRole('button', { name: 'Open' }).click()
  await page.getByRole('button', { name: 'Bars', exact: true }).click()
  await page.getByRole('button', { name: 'Update “Our CO2”' }).click()
  await expect(page).toHaveURL(/boards\/for-the-council/)
  await page.reload()
  await expect(page.locator('.tile')).toHaveCount(2)
  await expect(page.locator('.tile').last()).toHaveAttribute('aria-label', 'Our CO2')
  await tab(page, 'Review').click()
  const written = region(page, 'What it writes')
  await expect(written).toContainText('dashboards/for-the-council.yaml')
  await expect(written).toContainText('+    mark: grouped')
  await expect(written, 'the board follows the cases that are ticked, rather than naming two').not.toContainText('carbon_cap')
})

test('a board that somebody else has written meanwhile is not overwritten', async ({ page, request }) => {
  const tile = { title: 'CO2', show: 'emissions', mark: 'line', x: 'year', color: 'scenario' }
  const board = { digest: null, title: 'Shared', filters: { scenario: 'many' }, tiles: [{ tile }, { tile: { ...tile, title: 'Again' } }] }
  const { digest } = await (await request.put('/api/dashboards/shared', { data: board })).json()
  await page.goto('/#/boards/shared')
  await region(page, 'Again').hover()
  await page.getByRole('button', { name: 'More for Again' }).click()
  await page.getByRole('button', { name: 'Remove' }).click()
  await expect(region(page, 'Again')).toHaveCount(0)
  expect((await request.put('/api/dashboards/shared', { data: { ...board, digest, tiles: [{ tile: { ...tile, title: 'Theirs' } }] } })).ok()).toBe(true)
  expectRefusal(page)
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('which has changed in the meantime')).toBeVisible()
  await expect(region(page, 'Theirs'), 'the page shows the file as it is').toBeVisible()
  await page.getByRole('button', { name: 'Discard' }).click()
  await expect(page.getByText('which has changed in the meantime')).toHaveCount(0)
})

test('a board is cut by its filters, with the numbers behind each chart', async ({ page }) => {
  await page.goto('/#/boards/dispatch?case=base&case=carbon_cap')
  await expect(region(page, 'Output').locator('figure')).toHaveCount(3)
  await page.getByRole('button', { name: '2045', exact: true }).click()
  await expect(page).toHaveURL(/year=2045/)
  await page.locator('.filters').getByRole('button', { name: 'carbon_cap', exact: true }).click()
  await expect(page).toHaveURL(/scenario=carbon_cap/)
  await region(page, 'Output').hover()
  await region(page, 'Output').getByRole('button', { name: 'Table' }).click()
  await expect(region(page, 'Output').getByRole('table')).toHaveCount(3)
  await expect(region(page, 'Output').getByRole('table').first().getByRole('columnheader'), 'an hour a column').toHaveCount(25)
})

test('a changed scenario is solved, and is beside what it was', async ({ page }) => {
  await page.goto('/#/review?of=cheap_solar')
  await expect(region(page, 'What it writes')).toContainText('-levers: {solar_cost: 0.6}')
  await expect(region(page, 'What it writes')).toContainText('+levers: {solar_cost: 0.5}')
  await page.getByRole('button', { name: 'Solve cheap_solar' }).last().click()
  const effect = region(page, 'What it does')
  await expect(effect.getByRole('region', { name: 'Key figures' }).getByRole('rowheader')).toHaveText(['before', 'now'], { timeout: 30_000 })
  await expect(effect.getByText('4 rows differ')).toBeVisible()
  const first = effect.getByRole('region', { name: 'Quantities' }).getByRole('button')
  await first.nth(1).click()
  await expect(effect.locator('figure').first()).toBeVisible()
  const name = (await first.nth(1).textContent())!
  await expect(effect.getByRole('heading', { level: 3, name: new RegExp(`^${name},`) }), 'the entry that is picked is drawn').toBeVisible()
})

test('an entry says what it is made from, down to the file of an input', async ({ page }) => {
  await page.goto('/#/explore?show=balance')
  await expect(page.getByText('The model has no entry of that name'), 'a price is not a quantity').toBeVisible()
  await page.goto('/#/explore?show=dual.balance')
  const details = page.getByRole('complementary', { name: 'Details' })
  await expect(details.locator('.katex').first()).toBeVisible()
  await details.getByRole('link', { name: 'load' }).click()
  await expect(page.getByRole('heading', { name: 'load', level: 1 })).toBeVisible()
  await expect(details).toContainText('from raw.load_shape')
})

test('the model of a scenario has its patches in it', async ({ page }) => {
  await page.goto('/#/model?scenario=impossible')
  await expect(page.locator('main .katex').first()).toBeVisible()
  await expect(page.locator('main').getByText('no_power')).toBeVisible()
  await page.getByRole('button', { name: 'YAML' }).click()
  const yaml = page.getByRole('textbox', { name: 'The model, in YAML' })
  await yaml.press('Control+End')
  await expect(yaml, 'the end of the constraints').toContainText('no_power:')
  await expect(yaml, 'it is put together from several files, so it is for reading').toHaveAttribute('aria-readonly', 'true')
})

test('a query becomes a chart, and a view goes on a board', async ({ page }) => {
  await page.goto('/#/sql')
  await page.getByLabel('Query').fill('select scenario, year, sum(value) as mw from scenarios join total using (run) group by all order by scenario desc, mw desc')
  await page.getByRole('button', { name: 'Run' }).click()
  await page.getByLabel('draw as').selectOption('line')
  await page.getByLabel('x', { exact: true }).selectOption('year')
  await page.getByLabel('y', { exact: true }).selectOption('mw')
  await expect(page.getByRole('alert')).toContainText('several rows for year 2030')
  await page.getByLabel('color', { exact: true }).selectOption('scenario')
  await expect(lines(page, 'blue'), 'base has the colour it has everywhere').toHaveCount(1)
  const across = [...(await lines(page, 'blue').getAttribute('d'))!.matchAll(/[ML]([\d.]+)/g)].map((point) => Number(point[1]))
  expect(across, 'a line runs from left to right, whatever the order of the rows').toEqual([...across].sort((a, b) => a - b))
  expect(across, 'one point a period').toHaveLength(4)
  await expect(page.getByText('views/your_view.sql')).toBeAttached()
  await page.getByText('Tables', { exact: true }).click()
  await page.getByRole('button', { name: 'headline', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Add to board' })).toBeVisible()
})

test('a query that is refused says why', async ({ page }) => {
  await page.goto('/#/sql')
  await page.getByLabel('Query').fill('drop table scenarios')
  expectRefusal(page)
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('alert')).toContainText('Write one SELECT')
})

for (const path of ['boards/overview', 'explore?show=p', 'explore?show=total&mark=table', 'boards/pathway', 'boards/dispatch', 'review', 'review?since=cases', 'model', 'model?as=edit', 'sql'])
  test(`a phone has ${path} without scrolling sideways`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto(`/#/${path}`)
    await expect(page.locator('main h1')).toBeVisible()
    await page.waitForLoadState('networkidle')
    const [wide, across] = await page.evaluate(() => [document.querySelector('main')!.scrollWidth, document.querySelector('main')!.clientWidth])
    expect(wide).toBeLessThanOrEqual(across!)
  })

test('a phone has the model behind a button', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(region(page, 'Results')).toBeHidden()
  await page.getByRole('button', { name: 'Browse' }).click()
  await region(page, 'Results').getByRole('link', { name: /^emissions/ }).click()
  await expect(page.getByRole('heading', { name: 'emissions', level: 1 })).toBeVisible()
  await expect(region(page, 'Results')).toBeHidden()
})

test('a board that takes a while to load is there, however often a solve is done meanwhile', async ({ page }) => {
  let left = 30
  await page.route('**/api/jobs', async (route) => {
    left -= 1
    const job = { scenario: 'base', levers: {}, label: 'base', by: null, ahead: 0, run: null, error: null, submitted: '2026-01-01T00:00:00+00:00', started: null, ended: null }
    await route.fulfill({ json: Array.from({ length: 30 }, (_, at) => ({ ...job, id: at + 1, state: at < left ? 'queued' : 'done' })) })
  })
  let asked = 0
  await page.route('**/api/dashboards/pathway?**', async (route) => {
    asked += 1
    await new Promise((resolve) => setTimeout(resolve, 2_500))
    await route.continue().catch(() => undefined)
  })
  await page.goto('/#/boards/pathway?case=base')
  await expect(region(page, 'Emissions')).toBeVisible({ timeout: 7_000 })
  expect(left, 'solves were done meanwhile').toBeLessThan(29)
  const before = asked
  await expect.poll(() => asked, 'and what was done meanwhile is asked for').toBeGreaterThan(before)
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})
