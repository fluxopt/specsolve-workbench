import { expect, test, type Locator, type Page } from '@playwright/test'

import type { Dimension, Entry, Aggregation } from '../src/api'
import { choices, drawnAs, marks, misfit, settled, tileOf, viewOf, type Scope, type View } from '../src/view'
import { column, feature, list, open, pull, put, row, select, values } from './columns'

/** What runs from one zone to another: an arrow on the map, as wide as its number, or a ribbon of a Sankey. */
test.use({ baseURL: 'http://localhost:8769' })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

type Row = Record<string, string | number>
interface Answer {
  rows: Row[]
  places?: Record<string, { file: string; at: Record<string, [number, number]> }>
}
type Point = [number, number]
const figure = (page: Page, of: string) => page.locator(`main figure.${of}`)
const FLOWS = '/#/explore?show=hours%20*%20flow&mark=flows&x=origin&color=zone&over.snapshot=sum&case=base'
const SANKEY = FLOWS.replace('mark=flows', 'mark=sankey')

/** The page at *path*, with the answer to its tile changed by *change*, and that answer. */
async function opened(page: Page, path: string, change: (answer: Answer) => void = () => {}): Promise<Answer> {
  let last: Answer
  await page.route('**/api/tile', async (route) => {
    const response = await route.fetch()
    last = await response.json()
    change(last)
    await route.fulfill({ response, json: last })
  })
  await page.goto(path)
  await expect(page.locator('main figure').first()).toBeVisible()
  return last!
}

interface Arrow {
  name: string
  from: Point
  to: Point
  wide: number
  fill: string
}
/** Each arrow of a map as it is drawn, the first at the bottom. */
const arrows = (of: Locator): Promise<Arrow[]> =>
  of.locator('.arrows path').evaluateAll((all) =>
    all.map((one) => {
      const box = one.closest('svg')!.getBoundingClientRect()
      const corners = one.getAttribute('d')!.match(/-?[\d.]+(e-?\d+)?/g)!.map(Number)
      const at = (corner: number): [number, number] => [box.x + corners[2 * corner]!, box.y + corners[2 * corner + 1]!]
      const [left, tip, right] = [at(0), at(3), at(6)]
      return {
        name: one.getAttribute('data-ts-key')!.split(':').at(-1)!, from: [(left[0] + right[0]) / 2, (left[1] + right[1]) / 2] as [number, number], to: tip,
        wide: Math.hypot(left[0] - right[0], left[1] - right[1]), fill: getComputedStyle(one).fill,
      } // prettier-ignore
    }),
  )
/** The place on the screen of the dot of each zone. */
const dots = (of: Locator): Promise<Record<string, Point>> =>
  of.locator('[data-ts-key="dots"] path').evaluateAll((all) =>
    Object.fromEntries(all.map((one) => [one.getAttribute('data-ts-key')!.match(/([^:]+)\|[^|]+$/)![1]!, ((box) => [box.x + box.width / 2, box.y + box.height / 2])(one.getBoundingClientRect())])),
  )
const far = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1])
const between = (a: Point, b: Point, t: number): Point => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
const nameOf = (row: Row) => `${row.origin} to ${row.zone}`

test('a click draws what each zone sends to another, and every arrow says so', async ({ page }) => {
  await page.goto('/#/explore?show=hours%20*%20flow&case=base&case=more_grid')
  const asked = page.waitForResponse((response) => response.url().endsWith('/api/tile') && response.request().postData()!.includes('"to":"zone"'))
  await page.getByRole('button', { name: 'Flows', exact: true }).click()
  const { rows }: Answer = await (await asked).json()
  await expect(column(page, 'origin')).toContainText('From')
  await expect(column(page, 'zone')).toContainText('To')
  await expect(column(page, 'scenario')).toContainText('Panels')
  await expect(column(page, 'snapshot')).toContainText('sum of all')
  await expect(page.locator('main')).toContainText('Added up over snapshot (1460).')
  await expect(figure(page, 'map')).toHaveCount(2)
  const first = figure(page, 'map').first()
  const sent = rows.filter((row) => row.scenario === 'base' && (row.value as number) > 100)
  await expect.poll(async () => (await arrows(first)).length).toBeGreaterThanOrEqual(sent.length)

  const [drawn, at] = [await arrows(first), await dots(first)]
  const most = Math.max(...rows.map((row) => row.value as number))
  const widest = Math.max(...(await Promise.all([first, figure(page, 'map').last()].map(arrows))).flat().map(({ wide }) => wide))
  for (const row of sent) {
    const { from, to, wide } = drawn.find(({ name }) => name === nameOf(row))!
    expect(far(from, at[row.origin!]!), `${nameOf(row)} starts at ${row.origin}`).toBeLessThan(far(from, at[row.zone!]!) / 2)
    expect(far(to, at[row.zone!]!), `and ends at ${row.zone}`).toBeLessThan(far(to, at[row.origin!]!) / 2)
    if (wide > 2) expect(wide / widest, 'as wide as its number, in both panels').toBeCloseTo((row.value as number) / most, 2)
  }
  await expect(first.locator('svg text'), 'each zone has its name').toHaveCount(9)
  for (const { name, from, to } of drawn.slice(0, 6)) {
    await page.mouse.move(...between(from, to, 0.45))
    await expect(page.getByRole('status')).toContainText(name)
    await expect(page.getByRole('status')).toContainText('MWh')
  }
})

test('the cards say from where to where, and the arrows are back once there are two ends again', async ({ page }) => {
  await page.goto(FLOWS)
  const mark = (name: string) => page.getByRole('group', { name: 'Draw as' }).getByRole('button', { name, exact: true })
  await open(page, 'snapshot')
  await expect(row(page, 'snapshot as').getByRole('button')).toHaveText([/^From/, /^To/, /^Panels/, 'Not on the chart'])
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Take zone off the chart' }).click()
  await expect(column(page, 'zone')).toContainText('sum of all')
  await expect(column(page, 'origin')).toContainText('X axis')
  await expect(page.locator('main')).toContainText('Flows does not fit: nothing is at its other end.')
  await put(page, 'zone', 'zone as', 'Colour')
  await expect(mark('Flows')).toHaveAttribute('aria-pressed', 'true')
  await select(page, 'zone', 'Rhine')
  await expect(mark('Bars')).toHaveAttribute('aria-pressed', 'true')
  await open(page, 'zone')
  await list(page)
  await values(page).getByText('Elbe', { exact: true }).click()
  await page.keyboard.press('Escape')
  await expect(mark('Flows'), 'two zones are an end').toHaveAttribute('aria-pressed', 'true')
  await expect(column(page, 'zone')).toContainText(/To.*only (Elbe, Rhine|Rhine, Elbe)/)
  await expect.poll(async () => [...new Set((await arrows(figure(page, 'map'))).map(({ name }) => name.split(' to ')[1]))].sort()).toEqual(['Elbe', 'Rhine'])
  await pull(page, feature(page, 'origin'), column(page, 'zone'))
  await expect(column(page, 'zone')).toContainText('From')
  await expect(column(page, 'origin')).toContainText('To')
  await expect.poll(async () => [...new Set((await arrows(figure(page, 'map'))).map(({ name }) => name.split(' to ')[0]))].sort(), 'a reader may turn them around').toEqual(['Elbe', 'Rhine'])
})

test('two directions lie beside each other, each on the right of its way', async ({ page }) => {
  await opened(page, FLOWS, ({ rows }) => rows.forEach((row) => (row.value = 100)))
  await expect(figure(page, 'map').locator('.arrows path')).toHaveCount(30)
  const drawn = await arrows(figure(page, 'map'))
  for (const there of drawn) {
    expect(there.wide, 'the most that a row has is the widest, and not what a zone sends in all').toBeGreaterThan(15)
    const back = drawn.find(({ name }) => name === there.name.split(' to ').toReversed().join(' to '))!
    const [here, other] = [between(there.from, there.to, 0.5), between(back.from, back.to, 0.5)]
    const [x, y] = [there.to[0] - there.from[0], there.to[1] - there.from[1]]
    const side = (x * (other[1] - here[1]) - y * (other[0] - here[0])) / Math.hypot(x, y)
    expect(-side, `${there.name} covers nothing of the way back, which is on its left`).toBeGreaterThan(there.wide)
  }
})

test('a line with numbers for one direction has its arrows on it, and none is too thin to be seen', async ({ page }) => {
  const one: Record<string, number> = { 'Rhine to Elbe': 1e6, 'Rhine to Seine': -100 }
  await opened(page, FLOWS, (answer) => (answer.rows = answer.rows.filter((row) => nameOf(row) in one).map((row) => ({ ...row, value: one[nameOf(row)]! }))))
  await expect(figure(page, 'map').locator('.arrows path')).toHaveCount(2)
  const [drawn, at] = [await arrows(figure(page, 'map')), await dots(figure(page, 'map'))]
  for (const { name, from, to, wide } of drawn) {
    const [here, there] = name.split(' to ').map((zone) => at[zone]!) as [Point, Point]
    expect(far(between(from, to, 0.5), between(here, there, 0.5)), `${name} is in the middle of its line`).toBeLessThan(1)
    expect(wide, name).toBeGreaterThan(1.4)
  }
})

test('two places of one name are two places', async ({ page }) => {
  await opened(page, FLOWS, ({ places }) => (places!.zone!.at.Rhine = [20, 44]))
  await expect(figure(page, 'map').locator('[data-ts-key="dots"] path'), 'nine zones, one of which is at two places').toHaveCount(10)
  await expect(figure(page, 'map').locator('svg text').filter({ hasText: /^Rhine$/ }), 'and each has its name').toHaveCount(2)
})

test('a name stands where no arrow is, if there is such a place', async ({ page }) => {
  await opened(page, FLOWS, ({ rows }) => rows.forEach((row) => (row.value = ['Danube to Po', 'Rhine to Po'].includes(nameOf(row)) ? 100 : 0)))
  await expect(figure(page, 'map').locator('.arrows path')).toHaveCount(2)
  const names = await figure(page, 'map').locator('svg text').evaluateAll((all) => all.map((one) => one.getBoundingClientRect().toJSON() as DOMRect))
  for (const { name, from, to } of await arrows(figure(page, 'map')))
    for (const share of Array.from({ length: 41 }, (_, at) => at / 40)) {
      const [x, y] = between(from, to, share)
      expect(names.filter((one) => x >= one.x && x <= one.x + one.width && y >= one.y && y <= one.y + one.height).length, `${share} of the way from ${name}`).toBe(0)
    }
})

test('the keyboard reaches every arrow', async ({ page }) => {
  await opened(page, FLOWS)
  await expect(figure(page, 'map').locator('.arrows path').first()).toBeVisible()
  const left = new Set((await arrows(figure(page, 'map'))).map(({ name }) => name))
  await figure(page, 'map').locator('svg').first().focus()
  const said = page.getByRole('status')
  for (let step = left.size; step > 0; step--) {
    await expect(said).toContainText('MWh')
    const now = (await said.textContent())!
    const [name] = [...left].filter((one) => now.startsWith(one))
    expect(name, `${now} is one that was not there before`).toBeDefined()
    left.delete(name!)
    await page.keyboard.press('ArrowRight')
    if (step > 1) await expect(said).not.toHaveText(now)
  }
})

test('what is below zero runs the other way, and what is nothing has no arrow', async ({ page }) => {
  await opened(page, FLOWS, ({ rows }) => rows.forEach((row) => (row.value = nameOf(row) === 'Seine to Rhine' ? -400 : nameOf(row) === 'Rhine to Seine' ? 100 : 1e-7)))
  await expect(figure(page, 'map').locator('.arrows path')).toHaveCount(2)
  const [large, small] = await arrows(figure(page, 'map'))
  expect([large!.name, small!.name], 'each is a shape of its own').toEqual(['Seine to Rhine', 'Rhine to Seine'])
  const { Seine, Rhine } = await dots(figure(page, 'map'))
  for (const one of [large!, small!]) expect(far(one.to, Seine!), 'both run to the Seine').toBeLessThan(far(one.to, Rhine!))
  expect(large!.wide / small!.wide, 'as wide as the number is far from zero').toBeCloseTo(4, 1)
  expect(far(between(large!.from, large!.to, 0.5), between(small!.from, small!.to, 0.5)), 'beside each other').toBeGreaterThan((large!.wide + small!.wide) / 2)
  await page.mouse.move(...between(large!.from, large!.to, 0.45))
  await expect(page.getByRole('status')).toContainText('Rhine to Seine')
  await expect(page.getByRole('status')).toContainText('400 MWh')
  await expect(page.getByText('below zero')).toHaveCount(0)
})

test('a share has a shade, and all arrows one width', async ({ page }) => {
  await page.goto('/#/explore?show=loading&case=base')
  await page.getByRole('button', { name: 'Flows', exact: true }).click()
  await expect(figure(page, 'map').locator('.arrows path')).toHaveCount(30)
  await expect(page.locator('main .scale')).toHaveText(/^01\s*$/)
  await expect(page.getByRole('button', { name: 'Sankey', exact: true }), 'shares are no parts of a whole').toHaveCount(0)
  const drawn = await arrows(figure(page, 'map'))
  expect(new Set(drawn.map(({ wide }) => wide.toFixed(1))).size).toBe(1)
  expect(new Set(drawn.map(({ fill }) => fill)).size).toBeGreaterThan(5)
})

test('a change has a colour for more and one for less, and keeps its direction', async ({ page }) => {
  const path = `${FLOWS.replace('case=base', 'case=more_grid')}&against=base`
  await opened(page, path, ({ rows }) => rows.forEach((row) => (row.value = nameOf(row) === 'Seine to Rhine' ? -400 : nameOf(row) === 'Rhine to Elbe' ? 100 : 0)))
  await expect(figure(page, 'map').locator('.arrows path')).toHaveCount(2)
  const [less, more] = await arrows(figure(page, 'map'))
  const { Rhine, Seine } = await dots(figure(page, 'map'))
  expect(less!.fill).not.toBe(more!.fill)
  expect(far(less!.to, Rhine!), 'less runs to the Rhine, and nothing runs back').toBeLessThan(far(less!.to, Seine!))
  await expect(page.locator('main .sizes')).toContainText('below zero')
  await page.mouse.move(...between(less!.from, less!.to, 0.45))
  await expect(page.getByRole('status')).toContainText('-400 MWh')
})

test('a zone without a place is named once, and its arrows are in the table alone', async ({ page }) => {
  await opened(page, FLOWS, ({ rows, places }) => {
    rows.forEach((row) => (row.value = 100))
    for (const { at } of Object.values(places!)) delete at.Glomma
  })
  await expect(page.getByText('Glomma has no place in places/zone.sql, and is in the table alone.')).toHaveCount(1)
  await expect(figure(page, 'map').locator('.arrows path'), 'three lines less, in both directions').toHaveCount(24)
  await expect(figure(page, 'map').locator('svg text')).toHaveCount(8)
})

test('without a line that carries anything there is nothing to draw, and that is said', async ({ page }) => {
  await page.goto(SANKEY.replace('case=base', 'case=no_trade'))
  await expect(page.getByText('Nothing of this selection is above zero, so nothing runs. The table has the numbers.')).toBeVisible()
  await page.goto(SANKEY.replace('case=base', 'case=base&case=no_trade'))
  await expect(figure(page, 'sankey')).toHaveCount(2)
  await expect(figure(page, 'sankey').last()).toContainText('Nothing is above zero here.')
  await page.goto(FLOWS.replace('case=base', 'case=no_trade'))
  await expect(figure(page, 'map').locator('svg text'), 'the zones are where they are').toHaveCount(9)
  await expect(figure(page, 'map').locator('.arrows path')).toHaveCount(0)
})

const total = (rows: Row[], some: (row: Row) => boolean) => rows.filter(some).reduce((sum, row) => sum + (row.value as number), 0)

test('a Sankey has a ribbon each, and a pixel is worth the same in every panel', async ({ page }) => {
  await opened(page, '/#/explore?show=hours%20*%20output&case=base&case=no_trade', ({ rows }) => rows.forEach((row) => (row.value = (row.value as number) * (row.scenario === 'base' ? 1 : 0.4))))
  const asked = page.waitForResponse((response) => response.url().endsWith('/api/tile') && response.request().postData()!.includes('"sankey"'))
  await page.getByRole('button', { name: 'Sankey', exact: true }).click()
  const { rows }: Answer = await (await asked).json()
  await expect(column(page, 'fuel')).toContainText('From')
  await expect(column(page, 'zone')).toContainText('To')
  await expect(figure(page, 'sankey')).toHaveCount(2)
  await expect(page.locator('main')).toContainText('in MWh')
  const worth: number[] = []
  for (const [at, scenario] of ['base', 'no_trade'].entries()) {
    const panel = figure(page, 'sankey').nth(at)
    const some = rows.filter((row) => row.scenario === scenario)
    await expect(panel.locator('.ts-chart__rect rect')).toHaveCount(6 + 9)
    for (const fuel of ['wind', 'gas', 'water', 'sun']) {
      const height = Number(await panel.locator(`rect[data-ts-key$="from ${fuel}"]`).getAttribute('height'))
      worth.push(total(some, (row) => row.fuel === fuel) / height)
    }
    const box = (await panel.locator('svg').first().boundingBox())!
    for (const name of await panel.locator('svg text').all()) {
      const { x, y, width, height } = await name.evaluate((one) => ((letters, { e, f }) => ({ x: letters.x + e, y: letters.y + f, width: letters.width, height: letters.height }))((one as SVGTextElement).getBBox(), (one as SVGTextElement).getScreenCTM()!))
      expect(x >= box.x && x + width <= box.x + box.width && y >= box.y && y + height <= box.y + box.height, `${await name.textContent()} is inside`).toBe(true)
    }
  }
  expect(Math.max(...worth) / Math.min(...worth), 'of any fuel, in both').toBeLessThan(1.01)
})

test('the pointer finds the ribbon that it is on, whatever its neighbour is', async ({ page }) => {
  const { rows } = await opened(page, SANKEY)
  const some = figure(page, 'sankey').locator('path')
  await expect(some.first()).toBeVisible()
  const on = (at: number, share: number) =>
    some.nth(at).evaluate((one, share): [number, number] => {
      const path = one as unknown as SVGPathElement
      const { x, y } = path.getPointAtLength(path.getTotalLength() * share)
      const box = path.closest('svg')!.getBoundingClientRect()
      return [box.x + x, box.y + y]
    }, share)
  const named = await some.evaluateAll((all) => all.map((one) => one.getAttribute('data-ts-key')!.match(/from (.+)","string:\d+:to (.+)"\]/)!.slice(1).join(' to ')))
  const sizes = named.map((name) => rows.find((row) => nameOf(row) === name)!.value as number)
  expect(sizes, 'the thin ones lie on the wide ones').toEqual(sizes.toSorted((a, b) => b - a))
  for (const share of [0.1, 0.5, 0.9]) {
    await page.mouse.move(1, 1)
    await expect(page.getByRole('status')).toHaveCount(0)
    await page.mouse.move(...(await on(named.length - 1, share)))
    await expect(page.getByRole('status')).toContainText(named.at(-1)!)
  }
  const end = (await figure(page, 'sankey').locator('rect[data-ts-key$="from Seine"]').boundingBox())!
  await page.mouse.move(end.x + end.width / 2, end.y + end.height / 2)
  const out = Math.round(total(rows, (row) => row.origin === 'Seine')).toLocaleString('en')
  await expect(page.getByRole('status')).toContainText('Seine')
  await expect(page.getByRole('status')).toContainText(`${out} MWh`)
})

test('a ribbon below zero turns around between zones, and is left out of a chain', async ({ page }) => {
  await opened(page, SANKEY, ({ rows }) => rows.forEach((row) => (row.value = nameOf(row) === 'Seine to Rhine' ? -400 : nameOf(row) === 'Rhine to Seine' ? 100 : 0)))
  await expect(figure(page, 'sankey').locator('path')).toHaveCount(2)
  const keys = await figure(page, 'sankey').locator('path').evaluateAll((all) => all.map((one) => one.getAttribute('data-ts-key')))
  expect(new Set(keys).size, 'each is a shape of its own').toBe(2)
  await expect(figure(page, 'sankey').locator('svg text')).toHaveText(['Rhine 500', 'Seine 500'])
  await expect(page.getByText('below zero')).toHaveCount(0)

  await page.goto('/#/sql')
  await page.getByRole('textbox').first().fill("select * from (values ('coal', 'Rhine', 5), ('wind', 'Rhine', -2), ('Rhine', 'load', 5)) as t(source, target, twh)")
  await page.getByRole('button', { name: 'Run' }).click()
  await page.getByLabel('draw as').selectOption('sankey')
  await page.getByLabel('x', { exact: true }).selectOption('source')
  await page.getByLabel('y', { exact: true }).selectOption('twh')
  await expect(page.locator('main table').first(), 'it has no other end yet').toBeVisible()
  await page.getByLabel('to', { exact: true }).selectOption('target')
  await expect(figure(page, 'sankey').locator('svg text')).toHaveText(['coal 5', 'Rhine 5', 'load 5'])
  const fills = await figure(page, 'sankey').locator('rect[data-ts-key]').evaluateAll((all) => all.map((one) => getComputedStyle(one).fill))
  expect(new Set(fills).size, 'coal and the Rhine send something, and have a colour each. The load has none').toBe(3)
  await expect(page.getByText('1 number is below zero, which no ribbon can be. The table has it.')).toBeVisible()
  await page.getByRole('textbox').first().fill("select * from (values ('Rhine', 'Elbe', 5), ('Rhine', 'Oder', -2)) as t(origin, zone, twh)")
  await page.getByRole('button', { name: 'Run' }).click()
  await page.getByLabel('x', { exact: true }).selectOption('origin')
  await page.getByLabel('to', { exact: true }).selectOption('zone')
  await expect(figure(page, 'sankey').locator('svg text'), 'nor in a query of zones, where turning it could make a circle').toHaveText(['Rhine 5', 'Elbe 5'])
  await expect(page.getByText('1 number is below zero, which no ribbon can be. The table has it.')).toBeVisible()
  await page.getByRole('textbox').first().fill("select * from (values ('Rhine', 'Elbe', 5), ('Elbe', 'Rhine', 2)) as t(source, target, twh)")
  await page.getByRole('button', { name: 'Run' }).click()
  await page.getByLabel('x', { exact: true }).selectOption('source')
  await page.getByLabel('to', { exact: true }).selectOption('target')
  await expect(page.getByText(/^The rows run in a circle, from \w+ to \w+ to \w+\. Give a name/)).toBeVisible()
})

test('a chain has the colours of the fuels, and a tile with arrows opens in the explorer', async ({ page }) => {
  await page.goto('/#/dashboards/lines?case=base')
  const region = (name: string) => page.getByRole('region', { name, exact: true })
  const energy = region('From the fuels to the load')
  await energy.scrollIntoViewIfNeeded()
  await expect(energy.locator('rect[data-ts-key$=":wind"]')).toBeVisible()
  const colour = (of: string) => energy.locator(`rect[data-ts-key$=":${of}"]`).evaluate((one) => getComputedStyle(one).fill)
  const [wind, coal, rhine, seine] = await Promise.all(['wind', 'coal', 'Rhine', 'Seine'].map(colour))
  expect(new Set([wind, coal, rhine]).size, 'each fuel its own, and a zone none').toBe(3)
  expect(rhine).toBe(seine)
  const places = await Promise.all(['wind', 'Rhine', 'load'].map(async (of) => (await energy.locator(`rect[data-ts-key$=":${of}"]`).boundingBox())!.x))
  expect(places, 'from the fuels through the zones to the load').toEqual(places.toSorted((a, b) => a - b))

  const full = region('How full each line is')
  await expect(full.locator('.arrows path')).toHaveCount(30)
  await full.getByRole('button', { name: 'Open', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Flows', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('main figure.map .arrows path')).toHaveCount(30)
})

test('of more names than there is room for, the largest are drawn', async ({ page }) => {
  const long = 'a name that is longer than the room beside a chart ever is'
  await opened(page, SANKEY, (answer) => (answer.rows = Array.from({ length: 60 }, (_, at) => ({ origin: at === 58 ? long : `a${at}`, zone: 'b', value: (at + 1) ** 6 }))))
  await expect(page.getByText('The 40 largest of 61 are drawn. The table has them all.')).toBeVisible()
  await expect(figure(page, 'sankey').locator('path')).toHaveCount(39)
  const names = figure(page, 'sankey').locator('svg text')
  await expect(names.filter({ hasText: /^a59 / })).toHaveCount(1)
  await expect(names.filter({ hasText: /^a name that .*… \d/ })).toHaveCount(1)
  const box = (await figure(page, 'sankey').locator('svg').first().boundingBox())!
  for (const { x, width } of await names.evaluateAll((all) => all.map((one) => one.getBoundingClientRect().toJSON() as DOMRect))) expect(x >= box.x && x + width <= box.x + box.width, 'every name is inside').toBe(true)
  const sides = await names.evaluateAll((all) => all.map((one) => [one.getAttribute('text-anchor'), one.getBoundingClientRect().y] as const))
  const tops = sides.flatMap(([side, y]) => (side === 'end' ? [y] : [])).sort((a, b) => a - b)
  expect(Math.min(...tops.slice(1).map((y, at) => y - tops[at]!)), 'and no name lies on another').toBeGreaterThan(12)
})

test('on a phone both fit the page', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#/dashboards/lines?case=base')
  await expect(page.locator('figure.map .arrows path').first()).toBeAttached()
  await expect(page.locator('figure.sankey rect').first()).toBeAttached()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

const dim = (name: string, more: Partial<Dimension> = {}): Dimension => ({ name, kind: 'text', is_axis: false, description: '', labels: ['a', 'b', 'c'], colors: {}, counted_by: null, has_places: false, ...more })
const DIMS = Object.fromEntries([dim('origin', { has_places: true }), dim('zone', { has_places: true }), dim('fuel'), dim('snapshot', { kind: 'number', labels: [0, 1, 2] })].map((one) => [one.name, one]))
const entryOf = (table: string, dims: string[], aggregation: Aggregation = 'sum') => ({ table, dims, usual: Object.fromEntries(dims.map((one) => [one, { aggregation, why: null }])), only: [] }) as unknown as Entry
const SCOPE: Scope = { entry: entryOf('primal.flow', ['origin', 'zone', 'snapshot']), dims: DIMS, compared: 'scenario', cases: ['base', 'high'], keep: {}, range: {} }
const OUTPUT: Scope = { ...SCOPE, entry: entryOf('expression.output', ['fuel', 'snapshot', 'zone']) }
const LINE: View = { show: 'primal.flow', mark: 'line', x: 'snapshot', color: 'scenario', facet: null, sorted: [], at: {}, over: { origin: 'sum', zone: 'sum' }, every: {}, against: null }
for (const [name, mark, before, scope, after] of [
  ['the zones run to each other, and the cases have the panels', 'flows', LINE, SCOPE, { x: 'origin', color: 'zone', facet: 'scenario', over: { snapshot: 'sum' } }],
  ['as the entry has them, whichever way they were on a heat map', 'flows', { ...LINE, mark: 'cells', x: 'zone', color: 'origin', facet: 'scenario', over: { snapshot: 'mean' } }, SCOPE, { x: 'origin', color: 'zone', facet: 'scenario', over: { snapshot: 'mean' } }],
  ['the panels stay, where the cases have none', 'flows', { ...LINE, mark: 'bar', x: 'origin', color: 'zone', facet: 'snapshot', over: {}, at: { scenario: 'base' } }, SCOPE, { x: 'origin', color: 'zone', facet: 'snapshot', over: {} }],
  ['the cases have the panels, whatever had them', 'flows', { ...LINE, mark: 'bar', x: 'origin', facet: 'snapshot', over: { zone: 'sum' } }, SCOPE, { x: 'origin', color: 'zone', facet: 'scenario', over: { snapshot: 'sum' } }],
  ['a fuel runs to a zone', 'sankey', { ...LINE, show: 'expression.output', over: { fuel: 'sum', zone: 'sum' } }, OUTPUT, { x: 'fuel', color: 'zone', facet: 'scenario', over: { snapshot: 'sum' } }],
  ['two on the chart come before a third', 'sankey', { ...LINE, mark: 'bar', x: 'fuel', color: 'zone', facet: 'scenario', over: { origin: 'sum', snapshot: 'sum' } }, { ...SCOPE, entry: entryOf('primal.flow', ['origin', 'fuel', 'zone', 'snapshot']) }, { x: 'fuel', color: 'zone', facet: 'scenario', over: { origin: 'sum', snapshot: 'sum' } }],
] as [string, 'flows' | 'sankey', View, Scope, Partial<View>][])
  test(`by a click on ${mark}, ${name}`, () => {
    expect(choices(before, scope), 'it is offered').toContain(mark)
    const view = drawnAs(before, mark, scope)
    expect(view).toMatchObject({ mark, sorted: [], ...after })
    const tile = tileOf(view, scope)
    expect(tile).toMatchObject({ mark: mark === 'flows' ? 'map' : 'sankey', x: after.x, to: after.color, color: null, y: null, facet: after.facet })
    const back = viewOf(tile, [], 'scenario')
    const of = { ...scope, cases: back.cases }
    expect(tileOf(settled({ ...back.view, show: view.show }, of), of), 'and a tile of a dashboard is opened as it was').toEqual(tile)
  })

for (const [name, view, scope, none] of [
  ['a price has no ribbon', LINE, { ...SCOPE, entry: entryOf('dual.transfer', ['origin', 'zone', 'snapshot'], 'mean') }, ['sankey']],
  ['nor has a change', { ...LINE, against: 'base' }, SCOPE, ['sankey']],
  ['a zone alone runs nowhere', LINE, { ...SCOPE, entry: entryOf('source.load', ['zone', 'snapshot']) }, ['flows', 'sankey']],
  ['a map has no place for a fuel', LINE, OUTPUT, ['flows']],
] as [string, View, Scope, ('flows' | 'sankey')[]][])
  test(`where nothing runs: ${name}`, () => {
    for (const mark of ['flows', 'sankey'] as const) {
      expect(choices(view, scope).includes(mark), mark).toBe(!none.includes(mark))
      expect(marks({ ...view, x: scope.entry.dims[0]!, color: 'snapshot' }, scope), 'and an hour is never an end').not.toContain(mark)
    }
  })

for (const [mark, view, scope, why] of [
  ['flows', { ...LINE, x: 'origin', color: null }, SCOPE, 'nothing is at its other end'],
  ['flows', { ...LINE, x: 'fuel', color: 'zone' }, OUTPUT, 'fuel has no places'],
  ['flows', { ...LINE, x: 'origin', color: 'snapshot' }, SCOPE, 'snapshot has no places'],
  ['sankey', { ...LINE, x: 'origin', color: 'snapshot' }, SCOPE, 'snapshot is a scale, and no end'],
  ['sankey', { ...LINE, x: 'origin', color: 'zone', against: 'base' }, SCOPE, 'a change is no part of a whole'],
  ['sankey', { ...LINE, x: 'origin', color: 'zone' }, { ...SCOPE, entry: entryOf('dual.transfer', ['origin', 'zone', 'snapshot'], 'mean') }, 'what origin tells apart does not add up'],
  ['sankey', { ...LINE, x: 'origin', color: 'zone', over: { snapshot: 'max' } }, SCOPE, 'highest and lowest values do not add up'],
] as ['flows' | 'sankey', View, Scope, string][])
  test(`why there is no ${mark}: ${why}`, () => {
    expect(marks(view, scope)).not.toContain(mark)
    expect(misfit(mark, view, scope)).toBe(why)
  })
