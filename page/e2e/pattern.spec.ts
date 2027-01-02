import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

import { patternsOf } from '../src/patterns'
import { column, feature, open, pull, put, row } from './columns'

/** A dash or a texture tells labels apart beside the colour, and a label has the same one wherever it is drawn. */
test.use({ viewport: { width: 1280, height: 1000 } })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

const BUILT = { title: 'Built', show: 'total', color: 'generator', x: 'year', at: {} }
const CASES = '?case=base&case=carbon_cap'

async function dashboard(page: Page, request: APIRequestContext, name: string, tile: object, cases = CASES, origin = '') {
  const body = { digest: null, title: name, filters: { scenario: 'many' }, tiles: [{ tile }] }
  expect((await request.put(`${origin}/api/dashboards/${name}`, { data: body })).ok()).toBe(true)
  await page.goto(`${origin}/#/dashboards/${name}${cases}`)
  await expect(page.locator('.tile figure').first()).toBeVisible()
  await page.waitForLoadState('networkidle')
}
const legend = (page: Page, name: string) => page.getByRole('list', { name, exact: true }).locator('li:not(.note)')
/** What a legend says of labels that look alike. */
const note = (page: Page) => page.locator('.legend .note')
/** How each line of the chart is dashed, by its colour. */
const dashes = (page: Page) =>
  page.locator('main figure .ts-chart__line path').evaluateAll((all) => all.map((one) => [one.getAttribute('stroke'), one.getAttribute('stroke-dasharray')]))
/** The boxes of the shapes with this *fill*, which for a texture is the end of its name. */
const shapes = (page: Page, fill: RegExp) =>
  page.locator('main figure .ts-chart').first().locator('[fill]').evaluateAll(
    (all, fill) => all.filter((one) => new RegExp(fill).test(one.getAttribute('fill')!)).map((one) => JSON.stringify(Object.values(one.getBoundingClientRect().toJSON()).map((side) => Math.round(Number(side))))),
    fill.source,
  ) // prettier-ignore

test('a line has the colour of one column and the dash of another', async ({ page, request }) => {
  await dashboard(page, request, 'dashed', { ...BUILT, mark: 'line', pattern: 'scenario' })
  await expect(legend(page, 'generator')).toHaveText(['solar', 'wind', 'gas'])
  await expect(legend(page, 'scenario')).toHaveText(['base', 'carbon_cap'])
  const of = (dash: string | null) => ['var(--yellow)', 'var(--blue)', 'var(--teal)'].map((color) => [color, dash])
  expect(await dashes(page), 'three whole lines, and three with the same dash').toEqual([...of(null), ...of('7 4')])
  expect(await legend(page, 'scenario').locator('path').evaluateAll((all) => all.map((one) => one.getAttribute('stroke-dasharray'))), 'as the legend says').toEqual([null, '7 4'])

  const plot = (await page.locator('main figure svg').first().boundingBox())!
  await page.mouse.move(plot.x + plot.width / 2, plot.y + plot.height / 2)
  await expect(page.locator('.ts-chart-tooltip').first()).toContainText('wind, carbon_cap')

  await page.getByRole('region', { name: 'Built', exact: true }).getByRole('button', { name: 'Table' }).click()
  await expect(page.locator('.grid thead th').first()).toHaveText('generator, scenario')
  await expect(page.locator('.grid tbody th')).toHaveText(['solar, base', 'solar, carbon_cap', 'wind, base', 'wind, carbon_cap', 'gas, base', 'gas, carbon_cap'])
})

test('a case keeps its dash when another one is not drawn', async ({ page, request }) => {
  await dashboard(page, request, 'kept-dash', { ...BUILT, mark: 'line', pattern: 'scenario' }, '?case=carbon_cap&case=cheap_solar')
  await expect(legend(page, 'scenario')).toHaveText(['carbon_cap', 'cheap_solar'])
  expect(new Set((await dashes(page)).map(([, dash]) => dash))).toEqual(new Set(['7 4', '2 3']))
})

test('a duration curve has a dash as well', async ({ page, request }) => {
  await dashboard(page, request, 'dashed-curve', { title: 'Output', show: 'p', mark: 'line', duration: ['hour', 'day'], lasts: 'weight', color: 'generator', pattern: 'scenario', at: { year: 2045 } })
  expect((await dashes(page)).map(([, dash]) => dash)).toEqual([null, null, null, '7 4', '7 4', '7 4'])
})

for (const [mark, tile, drawn] of [
  ['bar', { show: 'sum(weight * p, over=hour)', x: 'year', pattern: 'day', at: { scenario: 'base' } }, 3 * 4],
  ['grouped', { pattern: 'scenario' }, 3 * 4],
  ['area', { show: 'weight * p', x: 'hour', pattern: 'day', at: { scenario: 'base', year: 2045 } }, 3],
] as const)
  test(`the texture of ${mark} lies on the very shapes that it is of`, async ({ page, request }) => {
    await dashboard(page, request, `textured-${mark}`, { ...BUILT, mark, ...tile })
    const coloured = await shapes(page, /--(yellow|blue|teal)/)
    const textured = await shapes(page, /^url\(#.*-1\)$/)
    expect(textured, 'one for each colour').toHaveLength(drawn)
    for (const one of textured) expect(coloured).toContain(one)
    await expect(page.locator('pattern')).toHaveCount(7)
  })

const COST = { title: 'Cost', view: 'cost_parts', mark: 'bar', x: 'cost', y: 'scenario', pattern: 'part' }

test('bars on their side have it too, and no number at their end', async ({ page, request }) => {
  await dashboard(page, request, 'textured-side', COST)
  await expect(page.locator('main figure .ts-chart__text text'), 'it would be one of each part').toHaveCount(0)
  const textured = await shapes(page, /^url\(#/)
  const coloured = await shapes(page, /--blue/)
  expect(textured.length).toBeGreaterThan(3)
  for (const one of textured) expect(coloured).toContain(one)
  await expect(legend(page, 'part')).toHaveText(['gas built', 'gas run', 'solar built', 'wind built'])
})

for (const [name, place, least] of [['high', {}, 12], ['low', { height: 6 }, 6]] as const)
  test(`each bar beside another has room for its texture in a tile as ${name} as it gets`, async ({ page, request }) => {
    await dashboard(page, request, `textured-${name}`, { ...COST, mark: 'grouped', place }, `${CASES}&case=cheap_solar`)
    const heights = (await shapes(page, /--blue/)).map((box) => JSON.parse(box)[3])
    expect(heights).toHaveLength(3 * 4)
    expect(Math.min(...heights), 'two textures can be told apart in it').toBeGreaterThanOrEqual(least)
  })

test('a column can have the colour and the pattern, in one legend', async ({ page, request }) => {
  await dashboard(page, request, 'both', { ...BUILT, mark: 'line', pattern: 'generator', at: { scenario: 'base' } }, '?case=base')
  await expect(page.locator('.legend')).toHaveCount(1)
  const said = await legend(page, 'generator').locator('path').evaluateAll((all) => all.map((one) => [one.getAttribute('stroke'), one.getAttribute('stroke-dasharray')]))
  expect(said).toEqual([['var(--yellow)', null], ['var(--blue)', '7 4'], ['var(--teal)', '2 3']])
  expect(await dashes(page)).toEqual(said)
  await page.getByRole('button', { name: 'Colour of wind' }).locator('svg').click()
  await expect(page.getByRole('group', { name: 'Colours for wind' }), 'the dash is what a click changes the colour of').toBeVisible()
})

test('a picture of the tile has the texture', async ({ page, request }) => {
  const share = async (name: string, pattern: string | null) => {
    await dashboard(page, request, name, { ...BUILT, mark: 'bar', color: null, pattern, at: { scenario: 'base', generator: 'wind' } }, '?case=base')
    await page.getByRole('region', { name: 'Built', exact: true }).hover()
    await page.getByRole('button', { name: 'More for Built', exact: true }).click()
    const [file] = await Promise.all([page.waitForEvent('download'), page.locator('.pop').getByRole('button', { name: 'Picture as PNG' }).click()])
    const data = (await (await import('node:fs/promises')).readFile(await file.path())).toString('base64')
    return page.evaluate(async (data) => {
      const picture = await createImageBitmap(await (await fetch(`data:image/png;base64,${data}`)).blob())
      const canvas = new OffscreenCanvas(picture.width, picture.height).getContext('2d')!
      canvas.drawImage(picture, 0, 0)
      const { data: pixels } = canvas.getImageData(0, 0, picture.width, picture.height)
      let blue = 0
      for (let at = 0; at < pixels.length; at += 4) if (pixels[at]! < 60 && pixels[at + 2]! > 200) blue++
      return blue
    }, data)
  }
  const whole = await share('whole-picture', null)
  const textured = await share('textured-picture', 'year')
  expect(whole).toBeGreaterThan(10_000)
  expect(textured / whole, 'three of the four bars have something left out').toBeLessThan(0.9)
})

test('the explorer puts a column in a pattern, on a chart that has some', async ({ page }) => {
  await page.goto('/#/explore?show=primal.total&mark=line&x=year&color=generator&facet=scenario&case=base&case=carbon_cap')
  await expect(page.locator('main figure')).toHaveCount(2)
  await put(page, 'scenario', 'scenario as', 'Pattern')
  await expect(feature(page, 'scenario')).toContainText('Pattern')
  await expect(page.locator('main figure')).toHaveCount(1)
  await expect(legend(page, 'scenario')).toHaveText(['base', 'carbon_cap'])
  await expect(page).toHaveURL(/pattern=scenario/)

  const mark = (name: string) => page.getByRole('group', { name: 'Draw as' }).getByRole('button', { name, exact: true })
  await mark('Heat map').click()
  await expect(column(page, 'scenario'), 'a heat map has no pattern, so it gets a panel each').toContainText('Panels')
  await expect(page.locator('main figure')).toHaveCount(2)
  await open(page, 'scenario')
  await expect(row(page, 'scenario as').getByRole('button')).toHaveText([/^X axis/, /^Y axis/, /^Panels/])
})

test('with more regions than patterns they start again, and the legend warns of it', async ({ page }) => {
  await page.goto('http://localhost:8766/#/explore?show=primal.p&mark=line&x=snapshot&color=tech&pattern=scenario&over.bus=sum&case=base')
  await expect(page.locator('main figure')).toHaveCount(1)
  await pull(page, page.locator('.unused[data-channel="pattern"]'), column(page, 'bus'))
  await expect(feature(page, 'bus')).toContainText('Pattern')
  await expect(legend(page, 'bus')).toHaveCount(10)
  const dashed = await legend(page, 'bus').locator('path').evaluateAll((all) => all.map((one) => one.getAttribute('stroke-dasharray')))
  expect(dashed.slice(5), 'the sixth is as the first').toEqual(dashed.slice(0, 5))
  expect(new Set(dashed).size).toBe(5)
  await expect(note(page)).toHaveText('10 share 5 dashes, and some look alike.')
})

const WINTER = { mark: 'bar', show: 'weight * load', x: 'year', pattern: 'hour', at: { scenario: 'base', day: 'winter' } }
const PLANTS = { mark: 'bar', show: 'p', x: 'scenario', color: 'plant', pattern: 'plant', over: { snapshot: 'sum' } }
const TRADE = 'http://localhost:8769'
for (const [name, tile, said, origin] of [
  ['more hours than textures', WINTER, '24 share 8 textures, and some look alike.'],
  ['hours that have a colour each too', { ...WINTER, color: 'hour' }, null],
  ['hours that have a bar each', { ...WINTER, show: 'load', x: 'hour', at: { ...WINTER.at, year: 2045 } }, null],
  ['hours that have a panel each', { ...WINTER, show: 'load', facet: 'hour', range: { hour: [0, 9] } }, null],
  ['39 plants, of which 15 are grey', PLANTS, '39 share 8 textures, and some look alike.', TRADE],
] as const)
  test(`a legend says whether labels look alike: ${name}`, async ({ page, request }) => {
    await dashboard(page, request, `alike-${name.replaceAll(/\W+/g, '-')}`, { title: 'Alike', ...tile }, '?case=base', origin)
    await expect(legend(page, tile.pattern).first()).toBeVisible()
    await expect(note(page)).toHaveText(said === null ? [] : [said])
  })

test('a texture tells grey labels apart, so the legend does not say that they look alike', async ({ page, request }) => {
  const plants = (await (await request.get(`${TRADE}/api/entries`)).json()).dimensions.find(({ name }: { name: string }) => name === 'plant').labels.slice(0, 30)
  await dashboard(page, request, 'grey', { title: 'Grey', ...PLANTS, pattern: null, at: { plant: plants } }, '?case=base', TRADE)
  await expect(note(page)).toContainText('6 are grey and look alike.')
  await dashboard(page, request, 'grey-in-textures', { title: 'Grey', ...PLANTS, at: { plant: plants } }, '?case=base', TRADE)
  await expect(legend(page, 'plant')).toHaveCount(30)
  await expect(note(page)).toHaveCount(0)
})

test('a colour of the same name at the other end tells no two textures apart', async ({ page, request }) => {
  await dashboard(page, request, 'ends', { title: 'Room', show: 'room', mark: 'grouped', x: 'scenario', color: 'origin', pattern: 'zone' }, '?case=base', TRADE)
  await expect(note(page)).toHaveText('9 share 8 textures, and some look alike.')
})

test('a table has a row for each two labels that there is a number of', async ({ page, request }) => {
  const room = { title: 'Room', show: 'room', mark: 'grouped', x: 'scenario', color: 'origin', pattern: 'zone', at: { origin: ['Rhine', 'Ebro'], zone: ['Elbe', 'Seine'] } }
  await dashboard(page, request, 'room', room, '?case=base&case=more_grid', 'http://localhost:8769')
  await page.getByRole('region', { name: 'Room', exact: true }).getByRole('button', { name: 'Table' }).click()
  await expect(page.locator('.grid tbody th'), 'there is no line from Ebro to Elbe').toHaveText(['Rhine, Elbe', 'Rhine, Seine', 'Ebro, Seine'])
})

test('a label has the pattern of its place, one beyond the last has one that is free, and then they start again', () => {
  const every = ['a', 'b', 'c', 'd', 'e', 'f', 'g']
  expect([...patternsOf(['b', 'd'], every, 5)]).toEqual([['b', 1], ['d', 3]])
  expect([...patternsOf(['f', 'a', 'c'], every, 5)], 'which leaves the others theirs').toEqual([['f', 1], ['a', 0], ['c', 2]])
  expect([...patternsOf(every, every, 5).values()], 'the sixth is as the first').toEqual([0, 1, 2, 3, 4, 0, 1])
})
