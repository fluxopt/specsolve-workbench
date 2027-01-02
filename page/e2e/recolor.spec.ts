import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import * as chromatic from 'd3-scale-chromatic'

import { paint, sample } from '../src/colours'

/** A colour is chosen in the legend of a chart, and is in `colors.yaml` for every other. Each test has a draft of its own, because the project is shared. */
test.use({ baseURL: 'http://localhost:8768' })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

const tile = (page: Page, name: string) => page.getByRole('region', { name, exact: true })
const swatch = (page: Page, label: string, of = 'Standing capacity') => tile(page, of).getByRole('button', { name: `Colour of ${label}`, exact: true })
const colours = (page: Page, label: string) => page.getByRole('group', { name: `Colours for ${label}`, exact: true })
/** The colour of each label in the legend of *of*. */
const legend = (page: Page, of = 'Standing capacity') =>
  tile(page, of).locator('.legend li').evaluateAll((all) => Object.fromEntries(all.map((one) => [(one.lastElementChild as HTMLElement).innerText.trim(), one.querySelector<HTMLElement>('.dot')!.style.background.replace(/var\(--|\)/g, '')])))
/** How many bars of *of* have each colour. */
const bars = (page: Page, hue: string, of = 'Standing capacity') => tile(page, of).locator(`svg [fill="var(--${hue})"]`).count()
/** Every scale for a column, each a button. */
const scales = (page: Page, column: string) => page.getByRole('group', { name: `Scales for ${column}`, exact: true })
const search = (page: Page) => page.getByRole('searchbox', { name: 'Search the scales' })
const kind = (page: Page, name: string) => page.getByRole('group', { name: 'Kind of scale' }).getByRole('button', { name, exact: true })
/** What the panel says of the colour that a label has. */
const hint = (page: Page) => page.locator('.recolor').getByRole('status')
/** What the `colors.yaml` of the draft *name* says. */
const said = async (request: APIRequestContext, name: string) => ((await (await request.get(`/drafts/${name}/api/files/colors.yaml`)).json()) as { text: string }).text
/** What a browser makes of the colour of each step that the scale *name* shows of itself. */
const steps = (page: Page, column: string, name: string) =>
  scales(page, column).getByRole('button', { name, exact: true }).locator('i').evaluateAll((all) => all.map((one) => getComputedStyle(one).backgroundColor))
async function start(page: Page, request: APIRequestContext, name: string) {
  const answer = await request.post('/api/drafts', { data: { name } })
  expect(answer.status(), await answer.text()).toBe(201)
  await page.goto(`/drafts/${name}/#/dashboards/pathway`)
  await expect(swatch(page, 'wind')).toBeVisible()
}

test('a colour is chosen in the legend, and two labels change places on every chart', async ({ page, request }) => {
  await start(page, request, 'color-chosen')
  expect(await legend(page)).toEqual({ solar: 'yellow', wind: 'blue', gas: 'teal' })
  const [wind, gas] = [await bars(page, 'blue'), await bars(page, 'teal')]
  await swatch(page, 'wind').click()
  await expect(colours(page, 'wind').getByRole('button')).toHaveCount(27)
  await expect(colours(page, 'wind').getByRole('button', { name: 'blue', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await expect(colours(page, 'wind').getByRole('button', { name: 'teal', exact: true })).toHaveAttribute('title', 'teal, and gas gets blue')
  await colours(page, 'wind').getByRole('button', { name: 'teal', exact: true }).click()
  await expect.poll(() => legend(page)).toEqual({ solar: 'yellow', wind: 'teal', gas: 'blue' })
  await expect(colours(page, 'wind').getByRole('button', { name: 'teal', exact: true }), 'the panel is there for the next one').toHaveAttribute('aria-pressed', 'true')
  await expect.poll(async () => [await bars(page, 'teal'), await bars(page, 'blue')], 'and so do the bars').toEqual([wind, gas])
  await page.keyboard.press('Escape')
  await expect(colours(page, 'wind')).toHaveCount(0)
  await expect(swatch(page, 'wind'), 'the keyboard is where it was').toBeFocused()
  await page.goto('/drafts/color-chosen/#/explore?show=p&mark=area&x=hour&color=generator&at.year=2045&over.day=mean&case=base')
  const first = page.getByRole('list', { name: 'generator' }).getByRole('listitem').filter({ hasText: 'wind' })
  await expect(first.locator('.dot')).toHaveAttribute('style', /--teal/)
  await first.getByRole('button', { name: 'wind', exact: true }).click()
  await expect(page, 'the name of a label still shows it alone').toHaveURL(/generator=wind/)
  const { commits } = (await (await request.get('/api/drafts/color-chosen')).json()) as { commits: { message: string }[] }
  expect(commits.map((one) => one.message)).toEqual(['Change colors.yaml'])
})

test('one label has an automatic colour again, or all of its dimension', async ({ page, request }) => {
  await start(page, request, 'color-automatic')
  await swatch(page, 'solar').click()
  await page.getByRole('button', { name: 'Automatic for solar alone' }).click()
  await expect.poll(() => legend(page)).toEqual({ solar: 'orange', wind: 'blue', gas: 'teal' })
  await expect(page.getByRole('button', { name: /^Automatic/ }), 'it is').toHaveCount(0)
  await page.getByRole('button', { name: 'all of generator' }).click()
  const automatic = scales(page, 'generator').getByRole('button', { name: /^automatic/ })
  await expect(automatic).toHaveAttribute('aria-pressed', 'false')
  await automatic.click()
  await expect.poll(() => legend(page)).toEqual({ solar: 'blue', wind: 'orange', gas: 'teal' })
  await expect(automatic).toHaveAttribute('aria-pressed', 'true')
  expect(await said(request, 'color-automatic')).not.toContain('generator')
})

test('all labels of a dimension are drawn in a scale, but for one that stands apart', async ({ page, request }) => {
  await start(page, request, 'color-scale')
  await swatch(page, 'wind').click()
  await page.getByRole('button', { name: 'all of generator' }).click()
  await expect(scales(page, 'generator').getByRole('button', { pressed: true }), 'each has a name of its own').toHaveCount(0)
  await scales(page, 'generator').getByRole('button', { name: 'viridis' }).click()
  await expect(scales(page, 'generator').getByRole('button', { pressed: true })).toHaveText('viridis')
  expect(await said(request, 'color-scale')).toContain('\ngenerator: viridis\n')
  const drawn = () => tile(page, 'Standing capacity').locator('.legend .dot').evaluateAll((all) => all.map((one) => getComputedStyle(one).backgroundColor))
  await expect.poll(drawn).toEqual(await steps(page, 'generator', 'viridis'))
  await kind(page, 'Ordered').click()
  await scales(page, 'generator').getByRole('button', { name: 'magma' }).click()
  await expect.poll(drawn).toEqual(await steps(page, 'generator', 'magma'))
  await page.getByRole('button', { name: 'wind', exact: true, pressed: false }).first().click()
  await colours(page, 'wind').getByRole('button', { name: 'teal', exact: true }).click()
  await expect.poll(async () => said(request, 'color-scale')).toContain('\ngenerator: {wind: teal, else: magma}\n')
  await expect(hint(page), 'a colour beside the steps of a scale can be told apart').toHaveCount(0)
})

test('a scale is found by its kind, by its name and by a colour that is short in it', async ({ page, request }) => {
  await start(page, request, 'color-sought')
  await swatch(page, 'wind').click()
  await page.getByRole('button', { name: 'all of generator' }).click()
  const names = () => scales(page, 'generator').getByRole('button').allInnerTexts()
  await expect(kind(page, 'Common')).toHaveAttribute('aria-pressed', 'true')
  expect(await names(), 'the few that most charts need').toHaveLength(11)
  const every: string[] = []
  for (const one of ['Ordered', 'Two-sided', 'Round', 'Distinct']) {
    await kind(page, one).click()
    every.push(...(await names()))
  }
  expect(every.slice(0, 4), 'by the alphabet').toEqual(['blues', 'bugn', 'bupu', 'gnbu'])
  expect([every.length, new Set(every).size], 'each scale is of one kind').toEqual([50, 50])
  for (const [typed, found] of [['VIRI', ['viridis']], ['hours', ['rainbow', 'sinebow']], ['green purple', ['pubugn', 'prgn']], ['two-sided blue', ['brbg', 'rdbu', 'rdylbu']], ['nothing', []]] as const) {
    await search(page).fill(typed)
    await expect.poll(names, `what ${typed} finds, of any kind`).toEqual(found)
  }
  await expect(page.getByText('No scale is called that.')).toBeVisible()
  await kind(page, 'Two-sided').click()
  await expect(search(page), 'a kind is instead of what was typed').toHaveValue('')
  await scales(page, 'generator').getByRole('button', { name: 'rdbu' }).click()
  await expect(scales(page, 'generator').getByRole('button', { pressed: true })).toHaveText('rdbu')
  expect(await said(request, 'color-sought')).toContain('\ngenerator: rdbu\n')
  await page.keyboard.press('Escape')
  await swatch(page, 'wind').click()
  await page.getByRole('button', { name: 'all of generator' }).click()
  await expect(kind(page, 'Two-sided'), 'it opens where its scale is').toHaveAttribute('aria-pressed', 'true')
})

test('the charts have a colour before they are read again, and no click is lost', async ({ page, request }) => {
  await start(page, request, 'color-quick')
  await swatch(page, 'gas').click()
  let [asked, go] = [0, () => {}]
  const held = new Promise<void>((release) => (go = release))
  await page.route('**/api/dashboards/pathway*', async (route) => {
    asked += 1
    await held
    await route.continue()
  })
  const saves: string[] = []
  page.on('request', (one) => one.method() === 'PUT' && saves.push((one.postDataJSON() as { color: string }).color))
  for (const hue of ['red', 'green', 'blue']) await colours(page, 'gas').getByRole('button', { name: hue, exact: true }).click({ noWaitAfter: true })
  await expect.poll(() => legend(page)).toEqual({ solar: 'yellow', wind: 'green', gas: 'blue' })
  expect(await bars(page, 'blue')).toBeGreaterThan(0)
  expect(saves).toEqual(['red', 'green', 'blue'])
  await page.getByRole('button', { name: 'all of generator' }).click()
  await scales(page, 'generator').getByRole('button', { name: 'viridis' }).click()
  await expect(scales(page, 'generator').getByRole('button', { pressed: true })).toHaveText('viridis')
  await expect(swatch(page, 'gas').locator('.dot'), 'the last of the three steps').toHaveAttribute('style', /light-dark/)
  expect(await said(request, 'color-quick')).toContain('\ngenerator: viridis\n')
  await expect.poll(() => asked, 'the charts are read again all the same').toBeGreaterThan(0)
  const before = await swatch(page, 'gas').locator('.dot').getAttribute('style')
  const [answer] = await Promise.all([page.waitForResponse('**/api/dashboards/pathway*'), go()])
  await answer.finished()
  await expect(swatch(page, 'gas').locator('.dot'), 'and have the same then').toHaveAttribute('style', before!)
})

test('a colour of ones own is used, and the panel says what it is hard to tell from', async ({ page, request }) => {
  await start(page, request, 'color-own')
  await swatch(page, 'gas').click()
  const [typed, use] = [page.getByLabel('Your own', { exact: true }), page.getByRole('button', { name: 'Use' })]
  await colours(page, 'gas').getByRole('button', { name: 'purple', exact: true }).click()
  await expect(hint(page)).toHaveText('Some colour-blind people cannot tell it from wind.')
  await typed.fill('#2f7f')
  await expect(use, 'half a code is none').toBeDisabled()
  await typed.fill('2F7FD0')
  await use.click()
  await expect(page.getByRole('group', { name: 'Your own, used already' }).getByRole('button')).toHaveAttribute('aria-pressed', 'true')
  expect(await said(request, 'color-own')).toContain("gas: '#2f7fd0'")
  await expect(hint(page)).toHaveText('It is hard to tell from wind.')
  await page.getByLabel('Your own, from a picker').fill('#fdfd96')
  await expect(typed).toHaveValue('#fdfd96')
  await typed.press('Enter')
  await expect(hint(page)).toHaveCount(0)
  await page.keyboard.press('Escape')
  await swatch(page, 'base', 'Emissions').click()
  await page.getByRole('button', { name: '#fdfd96' }).click()
  await expect.poll(() => said(request, 'color-own'), 'what is used already is one click away').toContain("base: '#fdfd96'")
})

test('a dark page has each colour so that it can be seen', async ({ page }) => {
  await page.goto('http://localhost:8765/#/dashboards/pathway')
  await swatch(page, 'wind').click()
  await page.getByRole('button', { name: 'all of generator' }).click()
  const first = async () => steps(page, 'generator', 'blues')
  const bright = await first()
  await page.emulateMedia({ colorScheme: 'dark' })
  expect(await first(), 'a scale starts near to the page').not.toEqual(bright)
  for (const name of Object.keys(chromatic).filter((one) => one.startsWith('interpolate')).map((one) => one.replace(/^interpolate|Default$/g, '').toLowerCase())) {
    await search(page).fill(name)
    const all = await steps(page, 'generator', name)
    expect(new Set(all).size, `${name} has a step for each label`).toBe(3)
    for (const one of all) expect(Number(/^oklch\(([\d.]+)/.exec(one)![1]), `${name} is not as dark as the page`).toBeGreaterThanOrEqual(0.43)
  }
})

test('the server knows how many colours each set has', () => {
  const [, text] = /^SETS = \{([^}]*)\}/m.exec(readFileSync(join(import.meta.dirname, '../../src/workbench/project.py'), 'utf-8'))!
  const sets = Object.entries(chromatic).filter(([, one]) => typeof one !== 'function' && typeof one[0] === 'string')
  expect(Object.fromEntries([...text!.matchAll(/'(\w+)': (\d+)/g)].map(([, name, size]) => [name, Number(size)]))).toEqual(
    Object.fromEntries(sets.map(([name, one]) => [name.replace('scheme', '').toLowerCase(), one.length])),
  )
})

test('a set of colours has each of them again as a dark shade, and no third time', () => {
  const drawn = Array.from({ length: 18 }, (_, at) => paint(`accent ${at}/18`))
  expect(new Set(drawn.slice(0, 16)).size).toBe(16)
  expect(drawn[8], 'the first one, darker').toContain(`color-mix(in oklab, ${chromatic.schemeAccent[0]} 60%, #000)`)
  expect(drawn.slice(16)).toEqual([paint(null), paint(null)])
  expect(new Set(sample('distinct', 30)).size, 'and distinct has 24').toBe(24)
})

test('colors.yaml is typed in the page', async ({ page, request }) => {
  await start(page, request, 'color-typed')
  await page.goto('/drafts/color-typed/#/model?as=files&file=colors.yaml')
  const text = page.getByRole('textbox', { name: 'colors.yaml' })
  await expect(text).toHaveValue(/generator: \{solar: yellow/)
  await text.fill('generator: {wind: blu}')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('alert')).toContainText("colors.yaml: generator.wind: 'blu' is no colour")
  await text.fill("generator: {wind: red, else: greys}")
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.goto('/drafts/color-typed/#/dashboards/pathway')
  await expect.poll(async () => (await legend(page)).wind).toBe('red')
})

test('a colour that cannot be saved says why, and nothing changes', async ({ page, request }) => {
  await start(page, request, 'color-refused')
  await page.route('**/api/colors', (route) => route.fulfill({ status: 422, json: { problems: ['colors.yaml is not YAML'] } }))
  await swatch(page, 'base', 'Emissions').click()
  await colours(page, 'base').getByRole('button', { name: 'red', exact: true }).click()
  await expect(page.getByRole('alert')).toHaveText('colors.yaml is not YAML')
  expect((await legend(page, 'Emissions')).base).toBe('pink')
})

test('each of 24 labels has a colour of its own, and the legend says how many have none', async ({ page }) => {
  await page.goto('http://localhost:8765/#/sql')
  const query = async (many: number) => {
    await page.getByLabel('Query').fill(`select 'item ' || (100 + i) as item, 1 as n from range(${many}) items(i)`)
    await page.getByRole('button', { name: 'Run' }).click()
  }
  await query(24)
  await page.getByLabel('draw as').selectOption('bar')
  for (const [channel, column] of [['x', 'item'], ['y', 'n'], ['color', 'item']] as const) await page.getByLabel(channel, { exact: true }).selectOption(column)
  const drawn = page.getByRole('list', { name: 'item' })
  const seen = () => drawn.locator('.dot').evaluateAll((all) => new Set(all.map((one) => getComputedStyle(one).backgroundColor)).size)
  await expect(drawn.getByRole('listitem')).toHaveCount(24)
  expect(await seen()).toBe(24)
  await query(27)
  await expect(drawn.getByRole('listitem').last()).toHaveText('3 are grey and look alike.')
})

test('a grey label that can have a colour is one click away from it', async ({ page }) => {
  await page.route('**/api/dashboards/pathway*', async (route) => {
    const answer = await route.fetch()
    const all = (await answer.json()) as { tiles: { title: string; colors?: unknown[] }[] }
    for (const one of all.tiles) if (one.title === 'Standing capacity') one.colors = []
    await route.fulfill({ response: answer, json: all })
  })
  await page.goto('http://localhost:8765/#/dashboards/pathway')
  await expect(tile(page, 'Standing capacity').locator('.legend li').last()).toHaveText('3 are grey and look alike. Click the grey to choose a colour or a scale.')
  await swatch(page, 'gas').click()
  await expect(colours(page, 'gas')).toBeVisible()
})

test('a chart of a query has no colours to change, whatever its labels are called', async ({ page }) => {
  await page.goto('/#/sql')
  await page.getByLabel('Query').fill("select 'constructor' as part, 1 as n union all select 'wind', 2")
  await page.getByRole('button', { name: 'Run' }).click()
  await page.getByLabel('draw as').selectOption('bar')
  for (const [channel, column] of [['x', 'part'], ['y', 'n'], ['color', 'part']] as const) await page.getByLabel(channel, { exact: true }).selectOption(column)
  await expect(page.getByRole('list', { name: 'part' }).getByRole('listitem')).toHaveCount(2)
  await expect(page.getByRole('button', { name: /^Colour of/ })).toHaveCount(0)
})
