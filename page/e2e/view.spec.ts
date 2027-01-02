import { expect, test, type APIRequestContext } from '@playwright/test'

import type { Dimension, Entry, Aggregation } from '../src/api'
import { moment, stepOf } from '../src/steps'
import { again, arranged, paramsOf, CHANNELS, choices, chosen, closer, drawnAs, isAggregable, isFree, misfit, labels, asDuration, marks, moved, followingFilters, ranged, settled, stacks, stepping, takes, tileOf, traded, viewIn, viewOf, withTerms, without, type Scope, type View } from '../src/view'
import { toParams } from '../src/place'

/** The same numbers on every run, so that a failure can be repeated. */
function random(seed: number) {
  return (below: number) => {
    seed = (seed * 1103515245 + 12345) % 2147483648
    return Math.floor((seed / 2147483648) * below)
  }
}

/** Where *dim* is in *view*, of all the places there are. */
const placesOf = (view: View, dim: string) => {
  const drawn = [...CHANNELS.filter((one) => view[one] === dim), ...view.sorted.filter((one) => one === dim).map(() => 'x')]
  return [...drawn, ...(dim in view.at ? ['at'] : []), ...(dim in view.over && !drawn.length ? ['over'] : [])]
}
const HOWS: Aggregation[] = ['sum', 'mean', 'max', 'min']
const knownIn = ({ entry, cases }: Scope) => [...entry.dims, ...(cases.length > 1 ? ['scenario'] : [])]

/** What is wrong with *view*, each in a sentence. It asserts nothing itself, because it is paramsOf of thousands. */
function faults(view: View, scope: Scope): string[] {
  const said = JSON.stringify(view)
  const known = knownIn(scope)
  const strange = CHANNELS.map((one) => view[one]).filter((dim) => dim !== null && dim !== 'scenario' && !known.includes(dim))
  return [
    ...known.filter((dim) => placesOf(view, dim).length !== 1).map((dim) => `${dim} is not in one place of ${said}`),
    ...strange.map((dim) => `${dim} is no dimension of ${said}`),
    ...Object.entries(view.at).filter(([dim, one]) => !labels(scope, dim).includes(one)).map(([dim, one]) => `${dim} has no label ${one} in ${said}`),
    ...(marks(view, scope).includes(view.mark!) ? [] : [`${view.mark} does not suit ${said}`]),
    ...(JSON.stringify(settled(view, scope)) === said ? [] : [`settling it again changes ${said}`]),
  ]
}

/** What holds in one scenario alone, so the cases drawn here have no row of it. */
const ELSEWHERE = 'dual.no_new_gas'

/** Views that moves and addresses of all kinds lead to: what is wrong with them, and each as a tile, in a random order. */
async function wander(request: APIRequestContext): Promise<{ wrong: string[]; tiles: string[] }> {
  const { entries, dimensions } = (await (await request.get('/api/entries')).json()) as { entries: Entry[]; dimensions: Dimension[] }
  const declared = Object.fromEntries(dimensions.map((dim) => [dim.name, dim]))
  const next = random(7)
  const one = <T>(of: readonly T[]) => of[next(of.length)]!
  const tiles = new Set<string>()
  const wrong: string[] = []
  for (const entry of entries.filter(({ only, table }) => only.length === 0 && table !== ELSEWHERE)) {
    const dims = withTerms(declared, entry)
    for (const cases of [['base'], ['base', 'carbon_cap']]) {
      const range: Scope['range'] = next(3) ? {} : { hour: ['6', '17'] }
      const scope: Scope = { entry, dims, compared: 'scenario', cases, range, keep: next(2) ? { generator: ['wind', 'gas'], year: ['2030'] } : {} }
      const known = knownIn(scope)
      let view = { ...arranged(scope), against: next(3) ? null : 'cheap_solar' }
      const look = () => (wrong.push(...faults(view, scope)), tiles.add(JSON.stringify(tileOf(view, scope))))
      look()
      for (let step = 0; step < 30 && known.length; step++) {
        const to = one(['x', 'color', 'pattern', 'facet', 'at', ...HOWS] as const)
        const dim = one(known)
        const together = HOWS.some((how) => how === to)
        if (['scenario', 'term'].includes(dim) && together) continue
        if (to === 'pattern' && !takes(view, scope, dim, to)) continue
        const before = view
        view = moved(view, dim, to, scope)
        look()
        const place = together ? 'over' : to
        const [some, more] = [one(known), one(known)]
        const swapped = traded(before, some, more, scope)
        wrong.push(...faults(swapped, scope))
        const isCurve = before.mark === 'duration' && swapped.mark !== 'duration'
        const third = known.filter((other) => other !== some && other !== more && !(isCurve && before.sorted.includes(other)))
        const is = (of: View, dim: string) => JSON.stringify([placesOf(of, dim), of.at[dim] ?? null, placesOf(of, dim)[0] === 'over' ? of.over[dim] : null])
        wrong.push(...third.filter((dim) => is(before, dim) !== is(swapped, dim)).map((dim) => `${dim} moved though ${some} and ${more} traded places in ${JSON.stringify(before)}`))
        const others = known.some((other) => other !== dim && !(other in before.over))
        if (others && placesOf(view, dim)[0] !== place) wrong.push(`${dim} did not go to ${to} from ${JSON.stringify(before)}`)
        const mark = one([view.mark!, ...choices(view, scope)])
        const drawn = drawnAs(view, mark, scope)
        /** Held at one label, though it was on the chart, nobody paramsOf for that, and its math says how to put it together. */
        const lost = (was: View, now: View) => entry.dims.filter((dim) => !['over', 'at'].includes(placesOf(was, dim)[0]!) && placesOf(now, dim)[0] === 'at' && !dims[dim]!.is_axis && isAggregable(scope, dim) && entry.usual[dim])
        const shrunk = [...lost(before, view).filter((other) => other !== dim || to !== 'at'), ...lost(before, swapped), ...lost(view, drawn)]
        if (shrunk.length) wrong.push(`only one ${shrunk} is left of ${JSON.stringify([before, view, swapped, drawn])}`)
        view = drawn
        look()
        if (view.mark !== mark) wrong.push(`it is not drawn as ${mark}, but ${JSON.stringify(view)}`)
      }
      const some = [null, 'scenario', 'nonsense', ...Object.keys(dims)]
      const any = () => ({ [one(Object.keys(dims))]: one(['2045', 'winter', 'gas', 'nonsense']) })
      for (let step = 0; step < 30; step++) {
        const [mark, how] = [one([null, 'area', 'line', 'duration', 'bar', 'cells', 'days', 'table'] as const), one(HOWS)]
        view = settled({ show: entry.table, against: view.against, mark, x: one(some), color: one(some), pattern: one(some), facet: one(some), sorted: [one(Object.keys(dims)), one(Object.keys(dims))], at: { ...any(), ...any() }, over: { [one(Object.keys(dims))]: how }, every: { [one(['hour', 'day', 'year'])]: one(['1', '2', '6', 'day', '5']) } }, scope)
        look()
      }
    }
  }
  const shuffled = [...tiles].map((tile) => [next(1e6), tile] as const).sort(([a], [b]) => a - b)
  return { wrong, tiles: shuffled.map(([, tile]) => tile) }
}

test('whatever is moved where, each dimension is in one place, the one it was moved to', async ({ request }) => {
  const { wrong, tiles } = await wander(request)
  expect(tiles.length, 'enough of them to mean something').toBeGreaterThan(500)
  expect(wrong.slice(0, 5)).toEqual([])
})

for (const part of [0, 1, 2])
  test(`the server draws whatever the explorer can ask for, ${part + 1} of 3`, async ({ request }) => {
    const { tiles } = await wander(request)
    for (const tile of tiles.slice(part * 40, part * 40 + 40)) {
      const drawn = await (await request.post('/api/tile', { data: { tile: JSON.parse(tile) } })).json()
      expect(drawn.problem ?? drawn.problems, `the server refuses ${tile}`).toBeUndefined()
    }
  })

const DIMS: Record<string, Dimension> = {
  year: { name: 'year', kind: 'number', is_axis: true, description: '', labels: [2030, 2045], colors: {}, counted_by: null, has_places: false },
  generator: { name: 'generator', kind: 'text', is_axis: false, description: '', labels: ['solar', 'wind', 'gas'], colors: {}, counted_by: null, has_places: false },
  hour: { name: 'hour', kind: 'number', is_axis: false, description: '', labels: Array.from({ length: 24 }, (_, at) => at), colors: {}, counted_by: null, has_places: false },
  snapshot: { name: 'snapshot', kind: 'time', is_axis: false, description: '', labels: Array.from({ length: 8760 }, (_, at) => new Date(Date.UTC(2030, 0, 1, at)).toISOString().slice(0, 19)), colors: {}, counted_by: 'hours', has_places: false },
  bus: { name: 'bus', kind: 'text', is_axis: false, description: '', labels: Array.from({ length: 30 }, (_, at) => `region ${at}`), colors: {}, counted_by: null, has_places: false },
}
const entryOf = (table: string, dims: string[], aggregation: Aggregation | null = 'sum') =>
  ({ table, dims, description: '', tex: null, uses: [], file: null, text: null, only: [], is_shared: false, unit: null, terms: null, usual: aggregation ? Object.fromEntries(dims.map((dim) => [dim, { aggregation, why: '' }])) : {} }) as Entry
const P: Scope = { entry: entryOf('primal.p', ['year', 'hour', 'generator']), dims: DIMS, compared: 'scenario', cases: ['base', 'other'], keep: {}, range: {} }

test('a quantity is first drawn over its longest scale, stacked by technology, a panel a case', () => {
  expect(arranged(P)).toEqual({ show: 'primal.p', mark: 'area', x: 'hour', color: 'generator', pattern: null, facet: 'scenario', sorted: [], at: { year: '2045' }, over: {}, every: {}, against: null })
})

test('a price is first drawn with a line a case', () => {
  const view = arranged({ ...P, entry: entryOf('dual.balance', ['year', 'hour'], 'mean') })
  expect([view.mark, view.x, view.color, view.facet]).toEqual(['line', 'hour', 'scenario', null])
  const by = arranged({ ...P, entry: entryOf('evaluate.dual(balance) / weight', ['year', 'hour', 'generator'], 'mean') })
  expect([by.color, by.facet], 'and so is what is made of one').toEqual(['scenario', 'generator'])
  expect(arranged({ ...P, entry: entryOf('evaluate.2 * p', ['year', 'hour', 'generator']) }).color, 'an amount is not').toBe('generator')
})

test('what was on a channel takes the place that is left', () => {
  const swapped = moved(arranged(P), 'scenario', 'color', P)
  expect([swapped.color, swapped.facet], 'they change places').toEqual(['scenario', 'generator'])
  const held = moved(arranged(P), 'year', 'facet', P)
  expect([held.facet, held.at], 'year was held, so now the cases are').toEqual(['year', { scenario: 'base' }])
})

test('what leaves the chart shows all of it, or what it did before', () => {
  const coloured = moved(arranged(P), 'year', 'color', P)
  expect([coloured.color, coloured.over, coloured.at], 'not the output of the first technology alone').toEqual(['year', { generator: 'sum' }, {}])
  const left = { at: { generator: 'gas' }, over: {} }
  expect(moved(arranged(P), 'year', 'color', P, left).at).toEqual({ generator: 'gas' })
  expect(without(coloured, 'year', P).at, 'a sweep is a solve each, the last one first').toEqual({ year: '2045' })
  expect(without(arranged(P), 'generator', { ...P, entry: entryOf('source.avail', P.entry.dims, null) }).at, 'no math says how').toMatchObject({ generator: 'solar' })
})

test('what leaves the chart takes nothing with it of the steps it was drawn in', () => {
  const steps = settled({ ...arranged(P), x: 'year', color: 'hour', at: { generator: 'gas' }, over: { hour: 'max' }, every: { hour: '6' } }, P)
  expect([steps.over, steps.every], 'the highest of every six hours').toEqual([{ hour: 'max' }, { hour: '6' }])
  const next = moved(steps, 'generator', 'color', P, { at: { hour: '6' }, over: {} })
  expect([next.at, next.over]).toEqual([{ hour: '6' }, {}])
})

test('the chart that was paramsOf for is back once the steps that did not suit it are gone', () => {
  const peaks = settled({ ...arranged(P), over: { hour: 'max' }, every: { hour: '6' } }, P)
  expect([peaks.mark, again(peaks, 'area', P).mark], 'peaks do not stack').toEqual(['line', 'line'])
  expect(again({ ...peaks, every: { hour: '1' } }, 'area', P)).toMatchObject({ mark: 'area', over: {} })
})

test('one value takes a column off the chart, and several bring it back to where it was', () => {
  const [one, same] = chosen(arranged(P), 'generator', ['gas'], P)
  expect([one.color, one.at, same.keep]).toEqual([null, { year: '2045', generator: 'gas' }, {}])
  const [two, kept] = chosen(one, 'generator', ['wind', 'solar'], P, undefined, 'color')
  expect([two.color, kept.keep], 'in the order that they always have').toEqual(['generator', { generator: ['solar', 'wind'] }])
  const [put, all] = chosen({ ...one, color: 'year', at: { generator: 'gas' } }, 'generator', ['solar', 'wind', 'gas'], kept, undefined, 'color')
  expect([put.color, put.over, all.keep], 'where another one is there now, they are put together').toEqual(['year', { generator: 'sum' }, {}])
  const [cases, of] = chosen(arranged(P), 'scenario', ['third'], P)
  expect([cases.at.scenario, of.cases], 'a case that was not ticked joins the others').toEqual(['third', ['base', 'other', 'third']])
})

test('a number goes in steps that all have as many labels', () => {
  const spaced = (gap: number): Scope => ({ ...P, dims: { ...DIMS, hour: { ...DIMS.hour!, labels: Array.from({ length: 200 }, (_, at) => at * gap) } } })
  const steps = (gap: number) => stepping(arranged(spaced(gap)), spaced(gap), 'hour').of.map(({ every }) => every)
  expect(steps(1)).toEqual(['2', '3', '4', '6', '12', '24', '48', '168'])
  expect(steps(3), 'six hours are two labels, and four are none').toEqual(['6', '12', '24', '48', '168'])
  expect(steps(5), 'a step of six would have two labels here and one there').toEqual(['10', '15', '20', '30', '60', '120', '240', '840'])
})

test('two dimensions trade places, on the chart and off it', () => {
  const start = arranged(P)
  expect(traded(start, 'generator', 'scenario', P)).toMatchObject({ color: 'scenario', facet: 'generator', x: 'hour', at: { year: '2045' }, over: {} })
  const across = traded(start, 'hour', 'year', P)
  expect(across, 'the other way round is the same').toEqual(traded(start, 'year', 'hour', P))
  expect(across).toMatchObject({ x: 'year', color: 'generator', facet: 'scenario', over: { hour: 'sum' }, at: {} })
  const curve = settled(asDuration(arranged(DAYS), DAYS), DAYS)
  expect(traded(curve, 'day', 'scenario', DAYS), 'cases are not sorted, so one is held').toMatchObject({ mark: 'duration', x: 'hour', color: 'day', sorted: [], facet: null, at: { scenario: 'base' } })
  expect(traded(curve, 'hour', 'scenario', DAYS), 'whichever of the two it is').toMatchObject({ mark: 'duration', x: 'day', color: 'hour', sorted: [], facet: null, at: { scenario: 'base' } })
})

test('a curve that is no longer one averages the days that it sorted', () => {
  const curve = settled(asDuration(arranged(DAYS), DAYS), DAYS)
  expect(curve.sorted).toEqual(['day'])
  for (const next of [drawnAs(curve, 'line', DAYS), moved(curve, 'year', 'x', DAYS)]) expect([next.mark, next.over.day, next.at.day]).toEqual(['line', 'mean', undefined])
})

const BALANCE: Entry = {
  ...entryOf('terms.balance', ['snapshot', 'bus', 'term']),
  terms: { wind: 'blue', gas: 'teal', load: 'field' },
}
const BALANCED: Scope = { ...P, entry: BALANCE, dims: withTerms(DIMS, BALANCE) }

test('a balance is first drawn as its terms on top of each other, and they are never aggregated', () => {
  const view = arranged(BALANCED)
  expect([view.mark, view.x, view.color, view.facet, view.over, view.at]).toEqual(['area', 'snapshot', 'term', 'scenario', { bus: 'sum' }, {}])
  expect(labels(BALANCED, 'term')).toEqual(['wind', 'gas', 'load'])
  const line = settled({ ...view, mark: 'line', color: 'bus', over: { term: 'sum' } }, BALANCED)
  expect([line.over, line.at], 'one of them is held, because together they are nothing').toEqual([{}, { term: 'wind' }])
})

test('more terms than there are colours are still what the first look tells apart', () => {
  const many: Entry = { ...BALANCE, terms: Object.fromEntries(Array.from({ length: 12 }, (_, at) => [`term ${at}`, null])) }
  expect(arranged({ ...BALANCED, entry: many, dims: withTerms(DIMS, many) }).color).toBe('term')
})

test('to hold what runs across puts something else there', () => {
  const alone = { ...P, entry: entryOf('expression.emissions', ['year']) }
  const held = moved(arranged(alone), 'year', 'at', alone)
  expect([held.x, held.at], 'a bar a case').toEqual(['scenario', { year: '2045' }])
})

test('cases side by side are never stacked, because they do not add up', () => {
  const view = settled({ ...arranged(P), mark: 'bar', x: 'year', color: 'scenario', facet: 'generator' }, P)
  expect(tileOf(view, P).mark).toBe('grouped')
  expect(marks(view, P)).not.toContain('area')
})

test('a view comes back from its address, and from the tile that a dashboard has of it', () => {
  const kept = { keep: { generator: ['wind', 'gas'] }, range: { hour: ['6', '17'] as [string, string] } }
  const stepped = settled({ ...arranged(P), every: { hour: '6' }, over: { hour: 'max' } }, P)
  for (const change of [arranged(P), moved(arranged(P), 'scenario', 'pattern', P), { ...arranged(P), against: 'low' }, moved(arranged(P), 'hour', 'sum', P), settled({ ...arranged(P), mark: 'cells' }, P), settled(asDuration({ ...arranged(P), sorted: [] }, P), P), stepped]) {
    const back = viewIn(toParams(paramsOf(change, kept, P.cases)))
    expect(back).toEqual({ view: change, kept })
    const scope = { ...P, ...kept }
    const tile = viewOf(tileOf(change, scope), [], 'scenario')
    expect(settled({ ...tile.view, show: change.show }, scope)).toEqual(change)
    expect([tile.cases, tile.kept]).toEqual([P.cases, kept])
  }
})

test('a pattern stacks with the colours if it adds up too, and is side by side with them if not', () => {
  const cases = moved(arranged(P), 'scenario', 'pattern', P)
  expect(cases, 'two cases are no parts of anything').toMatchObject({ mark: 'line', color: 'generator', pattern: 'scenario', facet: null })
  expect(misfit('area', cases, P)).toBe('what scenario tells apart does not add up')
  expect(tileOf(drawnAs(cases, 'bar', P), P)).toMatchObject({ mark: 'grouped', color: 'generator', pattern: 'scenario' })
  expect(tileOf(settled({ ...cases, mark: 'bar', x: 'year', color: null }, P), P), 'and so is a pattern alone').toMatchObject({ mark: 'grouped', color: null, pattern: 'scenario' })
  const regions = { ...P, entry: entryOf('primal.p', ['hour', 'site', 'generator']), dims: { ...DIMS, site: { ...DIMS.generator!, name: 'site' } } }
  const parts = moved(arranged(regions), 'site', 'pattern', regions)
  expect(parts).toMatchObject({ mark: 'area', color: 'generator', pattern: 'site', facet: 'scenario' })
  expect(tileOf(drawnAs(parts, 'bar', regions), regions).mark).toBe('bar')
})

test('what has a pattern gets a panel each on a chart that has none, or leaves it where the panels are taken', () => {
  const cases = moved(arranged(P), 'scenario', 'pattern', P)
  expect(choices(cases, P)).toContain('cells')
  expect(misfit('cells', cases, P)).toBe('scenario has a pattern')
  for (const mark of ['cells', 'table'] as const) expect(drawnAs(cases, mark, P)).toMatchObject({ mark, color: 'generator', pattern: null, facet: 'scenario' })
  const both = moved(moved(arranged(P), 'generator', 'pattern', P), 'year', 'color', P)
  expect(both).toMatchObject({ color: 'year', pattern: 'generator', facet: 'scenario' })
  expect(drawnAs(both, 'cells', P), 'all of the output, and not that of the first').toMatchObject({ pattern: null, facet: 'scenario', over: { generator: 'sum' } })
  const alone = { ...P, cases: ['base'] }
  const one = settled({ ...arranged(alone), color: 'year', pattern: 'generator', at: {} }, alone)
  expect(drawnAs(one, 'cells', alone), 'and a dimension of the entry as well as the cases').toMatchObject({ pattern: null, facet: 'generator' })
  const typical = { ...YEAR, entry: entryOf('primal.p', ['snapshot', 'hour', 'generator']) }
  const full = settled({ ...arranged(typical), color: 'hour', pattern: 'scenario', facet: 'generator', over: { hour: 'max' }, every: { hour: '6' } }, typical)
  expect([full.color, full.over]).toEqual(['hour', { hour: 'max' }])
  expect(drawnAs(full, 'days', typical), 'one of three has the panels, and no peak is left of the steps').toMatchObject({ color: null, pattern: null, facet: 'scenario', over: { hour: 'sum', generator: 'sum' }, at: {} })
  expect(again(cases, 'cells', P), 'a chart that was asked for before takes no pattern away').toBe(cases)
  expect(isFree(both, 'pattern')).toBe(false)
  expect(isFree(drawnAs(both, 'cells', P), 'pattern'), 'so none is offered there').toBe(false)
})

test('what has a pattern moves, and is put together, as what has a colour does', () => {
  const cases = moved(arranged(P), 'scenario', 'pattern', P)
  expect(traded(cases, 'scenario', 'generator', P)).toMatchObject({ color: 'scenario', pattern: 'generator' })
  expect(settled({ ...cases, x: null, color: null, pattern: 'generator' }, P), 'it is drawn, so it goes across before what is held').toMatchObject({ x: 'generator', pattern: null })
  const days = settled({ ...arranged(DAYS), x: 'hour', color: null, pattern: 'day', facet: 'scenario' }, DAYS)
  expect(settled(asDuration(days, DAYS), DAYS), 'the days are sorted with their hours').toMatchObject({ sorted: ['day'], pattern: null, facet: 'scenario' })
  const quarters = settled({ ...arranged(YEAR), x: 'bus', pattern: 'snapshot', over: { snapshot: 'max' } }, YEAR)
  expect([quarters.pattern, quarters.over], 'the highest of every quarter').toEqual(['snapshot', { snapshot: 'max' }])
  const tile = { ...tileOf(cases, P), at: { scenario: ['base', 'other'], year: 2045 } }
  expect(followingFilters(tile, [{ column: 'scenario', pick: 'many' }]).at).toEqual({ year: 2045 })
  expect(viewOf({ ...tile, pattern: 'snapshot.weekday' }, [], 'scenario').view).toMatchObject({ pattern: 'snapshot', every: { snapshot: '.weekday' } })
})

test('a pattern is for five labels at most', () => {
  expect(takes(arranged(YEAR), YEAR, 'generator', 'pattern')).toBe(true)
  expect(takes(arranged(YEAR), YEAR, 'bus', 'pattern'), '30 regions').toBe(false)
  expect(takes(arranged(YEAR), YEAR, 'snapshot', 'pattern'), 'four quarters of a year').toBe(true)
  expect(takes(arranged(YEAR), YEAR, 'bus', 'color')).toBe(true)
  const half = { ...YEAR, range: { snapshot: ['2030-01-01', '2030-06-30'] as [string, string] } }
  expect(takes(arranged(half), half, 'snapshot', 'pattern'), 'and two quarters, where six months would be too many').toBe(true)
  const some = { ...YEAR, keep: { bus: ['region 0', 'region 1'] } }
  const two = moved(arranged(some), 'bus', 'pattern', some)
  expect([two.pattern, two.facet]).toEqual(['bus', 'scenario'])
  const [six] = chosen(two, 'bus', Array.from({ length: 6 }, (_, at) => `region ${at}`), some)
  expect([six.pattern, six.over], 'one more than that is added up').toEqual([null, { bus: 'sum' }])
})

const YEAR: Scope = { ...P, entry: entryOf('primal.p', ['snapshot', 'bus', 'generator']) }
const every = (view: View, scope: Scope) => tileOf(view, scope).every

test('a year of hours is first drawn by the day, with its regions added up', () => {
  const view = arranged(YEAR)
  expect([view.x, view.color, view.facet, view.over, view.at]).toEqual(['snapshot', 'generator', 'scenario', { bus: 'sum' }, {}])
  expect(every(view, YEAR)).toEqual({ snapshot: 'day' })
  expect(every(settled({ ...view, mark: 'bar' }, YEAR), YEAR), 'bars need more room').toEqual({ snapshot: 'week' })
})

test('what the math does not say how to put together is held', () => {
  const scope = { ...YEAR, entry: entryOf('source.avail', ['snapshot', 'bus', 'generator'], null) }
  expect([arranged(scope).at, arranged(scope).over]).toEqual([{ bus: 'region 0' }, {}])
})

test('the steps get longer with everything else that is drawn, so that the server can draw them all', () => {
  const cases = Array.from({ length: 20 }, (_, at) => `case ${at}`)
  const scope = { ...YEAR, entry: entryOf('primal.p', ['snapshot', 'bus']), cases }
  const view = settled({ ...arranged(scope), x: 'snapshot', color: 'bus', facet: 'scenario' }, scope)
  expect(every(view, scope), '600 lines of 12 points').toEqual({ snapshot: 'month' })
  const five = { ...scope, cases: cases.slice(0, 5) }
  expect(every(settled({ ...view, facet: null }, { ...five, cases: ['case 0'] }), { ...five, cases: ['case 0'] })).toEqual({ snapshot: 'day' })
  expect(every(settled({ ...view, pattern: 'scenario', facet: null }, five), five), 'five times as many, in patterns').toEqual({ snapshot: 'week' })
  expect(every(settled({ ...view, every: { snapshot: '1' } }, scope), scope), 'five million points are not paramsOf for').toEqual({ snapshot: 'month' })
})

for (const [step, first, last, from, to] of [
  ['day', '2030-06-01T00:00:00', '2030-06-07T00:00:00', '2030-06-01', '2030-06-07'],
  ['week', '2030-06-03T00:00:00', '2030-06-10T00:00:00', '2030-06-03', '2030-06-16'],
  ['month', '2030-01-01T00:00:00', '2030-02-01T00:00:00', '2030-01-01', '2030-02-28'],
  ['quarter', '2030-04-01T00:00:00', '2030-07-01T00:00:00', '2030-04-01', '2030-09-30'],
  ['week', '2029-12-31T00:00:00', '2030-01-07T00:00:00', '2030-01-01', '2030-01-13'],
  ['week', '2030-12-23T00:00:00', '2030-12-30T00:00:00', '2030-12-23', '2030-12-31'],
  ['1', '2030-06-01T05:00:00', '2030-06-01T21:00:00', '2030-06-01T05:00:00', '2030-06-01T21:00:00'],
] as const)
  test(`a closer look from ${first.slice(0, 10)} has the last ${step} whole`, () => {
    const scope = step === '1' ? { ...YEAR, range: { snapshot: ['2030-06-01', '2030-06-03'] as [string, string] } } : YEAR
    const view = settled({ ...arranged(scope), every: { snapshot: step } }, scope)
    expect(stepping(view, scope, 'snapshot').on?.every ?? '1', 'the step that is looked at').toBe(step)
    const [next, kept] = closer(view, scope, 'snapshot', first, last)
    expect(kept.range).toEqual({ snapshot: [from, to] })
    expect(next.every, 'the finest that fits the part').toEqual({})
  })

const DAYS: Scope = {
  ...P,
  entry: entryOf('dual.balance', ['year', 'day', 'hour'], 'mean'),
  dims: { ...DIMS, day: { name: 'day', kind: 'text', is_axis: false, description: '', labels: ['winter', 'spring', 'summer'], colors: {}, counted_by: 'weight', has_places: false } },
}
const PLACED: Scope = {
  ...P,
  entry: entryOf('primal.p', ['snapshot', 'bus', 'generator']),
  dims: { ...DIMS, bus: { ...DIMS.bus!, has_places: true } },
}
for (const [name, scope, against] of [
  ['a change', PLACED, 'low'],
  ['a balance', { ...BALANCED, dims: withTerms(PLACED.dims, BALANCE) }, null],
] as const)
  test(`a map of ${name} has no slices, because what is below zero is no part of a whole`, () => {
    const view = drawnAs({ ...arranged(scope), against }, 'map', scope)
    expect([view.mark, view.x, view.color]).toEqual(['map', 'bus', null])
    expect(marks({ ...view, color: arranged(scope).color, facet: null }, scope)).not.toContain('map')
  })
const PRICED: Scope = { ...PLACED, entry: { ...entryOf('dual.balance', ['snapshot', 'bus']), usual: { snapshot: { aggregation: 'mean', why: 'a price' }, bus: { aggregation: 'mean', why: 'a price' } } } }
const PLACE = { show: 'primal.p', mark: 'line', x: 'snapshot', color: null, pattern: null, facet: null, sorted: [], at: {}, over: {}, every: {}, against: null } as View
for (const [name, before, scope, after] of [
  ['a year of output becomes a pie a region', arranged(PLACED), PLACED, { x: 'bus', color: 'generator', facet: 'scenario', over: { snapshot: 'sum' }, at: {} }],
  ['prices get a panel a case, because they are no parts', arranged(PRICED), PRICED, { x: 'bus', color: null, facet: 'scenario', over: { snapshot: 'mean' }, at: {} }],
  ['what was a line each is what the map is of', { ...PLACE, color: 'bus', at: { generator: 'wind' } }, PLACED, { x: 'bus', color: null, facet: 'scenario', over: { snapshot: 'sum' }, at: { generator: 'wind' } }],
  ['and what was added up is taken apart', { ...PLACE, color: 'generator', facet: 'scenario', over: { bus: 'sum' } }, PLACED, { x: 'bus', color: 'generator', facet: 'scenario', over: { snapshot: 'sum' }, at: {} }],
  ['what colour told apart and is no part gets the panels', { ...PLACE, show: 'dual.balance', x: 'bus', color: 'snapshot', at: { scenario: 'base' }, every: { snapshot: 'quarter' } }, PRICED, { x: 'bus', color: null, facet: 'snapshot', over: {}, at: { scenario: 'base' } }],
  ['and is put together where there is a panel each already', { ...PLACE, show: 'dual.balance', x: 'bus', color: 'snapshot', facet: 'scenario', every: { snapshot: 'quarter' } }, PRICED, { x: 'bus', color: null, facet: 'scenario', over: { snapshot: 'mean' }, at: {} }],
  ['the slices are of what adds up, if that had the panels', { ...PLACE, color: 'scenario', facet: 'generator' }, PLACED, { x: 'bus', color: 'generator', facet: 'scenario', over: { snapshot: 'sum' }, at: {} }],
  ['the slices stay the slices, if the panels add up too', { ...PLACE, color: 'generator', facet: 'year', at: { scenario: 'base' } }, { ...PLACED, entry: entryOf('primal.p', ['snapshot', 'bus', 'generator', 'year']) }, { x: 'bus', color: 'generator', facet: 'year', over: { snapshot: 'sum' }, at: { scenario: 'base' } }],
  ['the place leaves its panels to another', { ...PLACE, x: 'generator', mark: 'cells', color: 'snapshot', facet: 'bus', at: { scenario: 'base' }, every: { snapshot: 'quarter' } }, PLACED, { x: 'bus', color: null, facet: 'snapshot', over: { generator: 'sum' }, at: { scenario: 'base' } }],
  ['the panels stay where nothing had a colour', { ...PLACE, facet: 'generator', at: { scenario: 'base' } }, PLACED, { x: 'bus', color: null, facet: 'generator', over: { snapshot: 'sum' }, at: { scenario: 'base' } }],
  ['the cases have the panels, whatever had them', { ...PLACE, show: 'dual.balance', x: 'bus', color: 'scenario', facet: 'snapshot', every: { snapshot: 'quarter' } }, PRICED, { x: 'bus', color: null, facet: 'scenario', over: { snapshot: 'mean' }, at: {} }],
  ['all that a duration curve sorted is put together', { ...PLACE, mark: 'duration', x: 'hour', sorted: ['snapshot'], color: 'bus', at: { scenario: 'base' } }, { ...PLACED, entry: entryOf('primal.p', ['snapshot', 'hour', 'bus']) }, { x: 'bus', color: null, facet: null, over: { snapshot: 'sum', hour: 'sum' }, at: { scenario: 'base' } }],
  ['a panel keeps the mean that a reader chose', { ...PLACE, x: 'bus', color: 'snapshot', over: { snapshot: 'mean' }, at: { scenario: 'base', generator: 'wind' }, every: { snapshot: 'quarter' } }, PLACED, { x: 'bus', color: null, facet: 'snapshot', over: { snapshot: 'mean' }, at: { scenario: 'base', generator: 'wind' } }],
  ['what no math says how to put together is held', { ...PLACE, x: 'hour', color: 'bus' }, { ...PLACED, entry: entryOf('source.load', ['hour', 'bus'], null) }, { x: 'bus', color: null, facet: 'scenario', over: {}, at: { hour: '0' } }],
  ['the slices stay the slices beside a pattern, which gets the panels', { ...PLACE, color: 'generator', pattern: 'scenario' }, PLACED, { x: 'bus', color: 'generator', pattern: null, facet: 'scenario', over: { snapshot: 'sum' }, at: {} }],
  ['what had a pattern is put together where there is a panel each already', { ...PLACE, color: null, pattern: 'generator', facet: 'scenario' }, PLACED, { x: 'bus', color: null, pattern: null, facet: 'scenario', over: { snapshot: 'sum', generator: 'sum' }, at: {} }],
  ['of two dimensions with places, the one across stays there', { ...PLACE, x: 'generator', mark: 'bar', facet: 'scenario', over: { snapshot: 'sum', bus: 'sum' } }, { ...PLACED, dims: { ...PLACED.dims, generator: { ...DIMS.generator!, has_places: true } } }, { x: 'generator', color: null, facet: 'scenario', over: { snapshot: 'sum', bus: 'sum' }, at: {} }],
] as [string, View, Scope, Partial<View>][])
  test(`on a map, ${name}`, () => {
    expect(choices(before, scope), 'it is offered').toContain('map')
    const view = drawnAs(before, 'map', scope)
    expect(view).toEqual({ ...before, every: expect.anything(), mark: 'map', sorted: [], ...after })
    const tile = tileOf(view, scope)
    expect(tile).toMatchObject({ mark: 'map', x: after.x, y: null, color: after.color, facet: after.facet })
    const opened = viewOf(tile, [], 'scenario')
    const of = { ...scope, cases: opened.cases }
    expect(tileOf(settled({ ...opened.view, show: view.show }, of), of), 'and a tile of a dashboard is opened as it was').toEqual(tile)
  })

test('no map without places, nor of parts that do not add up', () => {
  expect(choices(arranged(P), P)).not.toContain('map')
  const pies = drawnAs(arranged(PLACED), 'map', PLACED)
  expect(marks(pies, PLACED)).toContain('map')
  expect(moved(pies, 'scenario', 'color', PLACED).mark, 'two cases are no whole').toBe('bar')
  const peaks = { ...pies, over: { snapshot: 'max' as const } }
  expect(marks(peaks, PLACED), 'nor are two peaks').not.toContain('map')
  expect(marks({ ...peaks, color: null }, PLACED), 'but one each has a size').toContain('map')
})

test('the means of months are no parts of a year, and their sums are', () => {
  const months = { ...arranged(PLACED), x: 'bus', color: 'snapshot', at: { generator: 'wind' }, every: { snapshot: 'quarter' } }
  expect(stacks(months, PLACED)).toBe(false)
  expect(stacks({ ...months, over: { snapshot: 'sum' } }, PLACED)).toBe(true)
  expect(tileOf(settled({ ...months, mark: 'bar' }, PLACED), PLACED).mark, 'so bars of them stand beside each other').toBe('grouped')
})

test('a duration curve is of all the time there is, and of one solve', () => {
  const view = settled(asDuration(arranged(DAYS), DAYS), DAYS)
  expect([view.x, view.sorted, view.at], 'the days were held, and are sorted with their hours').toEqual(['hour', ['day'], { year: '2045' }])
  expect(tileOf(view, DAYS)).toMatchObject({ mark: 'line', duration: ['hour', 'day'], x: null, color: 'scenario', every: {} })
  const panels = settled({ ...arranged(DAYS), x: 'hour', color: 'day', facet: 'scenario' }, DAYS)
  expect(settled(asDuration(panels, DAYS), DAYS), 'and so are the days that had a line each').toMatchObject({ sorted: ['day'], color: null, facet: 'scenario' })
  const averaged = moved(arranged(DAYS), 'day', 'mean', DAYS)
  expect(settled(asDuration(averaged, DAYS), DAYS), 'but not where they were put together').toMatchObject({ sorted: [], over: { day: 'mean' } })
  const line = settled({ ...view, mark: 'line' }, DAYS)
  expect([line.sorted, line.at], 'as a line it has one day at a time again').toEqual([[], { year: '2045', day: 'winter' }])
})

test('a dimension is put beside what is sorted, or taken out of it', () => {
  const start = settled(asDuration(arranged(DAYS), DAYS), DAYS)
  const coloured = moved(start, 'day', 'color', DAYS)
  expect([coloured.sorted, coloured.x, coloured.color]).toEqual([[], 'hour', 'day'])
  expect(moved(coloured, 'day', 'x', DAYS).sorted, 'and back').toEqual(['day'])
  const alone = moved(start, 'hour', 'mean', DAYS)
  expect([alone.x, alone.sorted, alone.over], 'the days are left to be sorted').toEqual(['day', [], { hour: 'mean' }])
})

test('what does not last is not sorted', () => {
  expect(marks(arranged(YEAR), YEAR)).toContain('duration')
  const across = settled({ ...arranged(YEAR), x: 'bus', color: null }, YEAR)
  expect(marks(across, YEAR), 'a region is no stretch of time').not.toContain('duration')
  expect(marks(settled({ ...arranged(P), x: 'year' }, P), P), 'and no more is a solve').not.toContain('duration')
  const long = settled({ ...asDuration(arranged(YEAR), YEAR), sorted: ['bus'] }, YEAR)
  expect([long.sorted, every(long, YEAR)], 'a long scale is sorted hour by hour, and not in steps').toEqual([[], {}])
})

test('the hours of a day run down in place of a colour, which gets a panel each', () => {
  const price = { ...YEAR, entry: entryOf('dual.balance', ['snapshot', 'bus'], 'mean') }
  const days = drawnAs(arranged(price), 'days', price)
  expect([days.mark, days.x, days.color, days.facet, days.over]).toEqual(['days', 'snapshot', null, 'scenario', { bus: 'mean' }])
  expect(tileOf(days, price)).toMatchObject({ mark: 'cells', x: 'snapshot', y: 'snapshot.hour', color: null, facet: 'scenario', every: { snapshot: 'week' } })
  const alone = { ...price, cases: ['base'] }
  expect(every(drawnAs(arranged(alone), 'days', alone), alone), 'one panel has room for each day').toEqual({ snapshot: 'day' })
  expect(drawnAs(arranged(YEAR), 'days', YEAR), 'the panels are taken, so technologies are added up').toMatchObject({ facet: 'scenario', over: { bus: 'sum', generator: 'sum' }, at: {} })
  const daily = (cases: string[]) => every(settled({ ...days, every: { snapshot: 'day' } }, { ...price, cases }), { ...price, cases })
  expect([daily(['a', 'b']), daily(['a', 'b', 'c'])], '17,520 numbers can be paramsOf for, and 26,280 cannot').toEqual([{ snapshot: 'day' }, { snapshot: 'week' }])
  const single = { ...YEAR, cases: ['base'] }
  expect(drawnAs(arranged(single), 'days', single), 'and beside each other where they are free').toMatchObject({ facet: 'generator', at: {} })
  const beside = settled({ ...arranged(YEAR), color: 'scenario', facet: 'generator' }, YEAR)
  expect(drawnAs(beside, 'days', YEAR), 'cases are compared before technologies are').toMatchObject({ mark: 'days', facet: 'scenario', over: { bus: 'sum', generator: 'sum' }, at: {} })
  expect(moved(days, 'bus', 'color', price), 'a region down the side makes it a plain heat map').toMatchObject({ mark: 'cells', color: 'bus' })
})

test('hours run down only where there are days that have some', () => {
  expect(marks(settled({ ...arranged(YEAR), color: null, facet: 'scenario' }, YEAR), YEAR)).toContain('days')
  expect(choices(arranged(YEAR), YEAR), 'a click makes room for it').toContain('days')
  expect(choices(arranged(P), P), 'the hour of a typical day is a number').not.toContain('days')
  const day = { ...YEAR, range: { snapshot: ['2030-06-01', '2030-06-01'] as [string, string] } }
  expect(choices(arranged(day), day), 'one day is a column').not.toContain('days')
  const weekly = { ...YEAR, dims: { ...DIMS, snapshot: { ...DIMS.snapshot!, labels: DIMS.snapshot!.labels.filter((_, at) => at % 168 === 0) } } }
  expect(choices(arranged(weekly), weekly), 'and a week has no hours').not.toContain('days')
  const solves = { ...YEAR, dims: { ...DIMS, snapshot: { ...DIMS.snapshot!, is_axis: true } } }
  expect(choices(settled({ ...arranged(solves), x: 'snapshot' }, solves), solves), 'nor has a time that is solved one by one').not.toContain('days')
  expect(settled({ ...arranged(weekly), mark: 'days', color: null }, weekly).mark, 'so an address that asks for it gets a line').toBe('line')
})

test('no step of the days across is less than a day', () => {
  const quarters = { ...DIMS.snapshot!, labels: Array.from({ length: 96 * 8 }, (_, at) => new Date(Date.UTC(2030, 5, 1, 0, 15 * at)).toISOString().slice(0, 19)) }
  const week = { ...YEAR, entry: entryOf('source.load', ['snapshot']), cases: ['base'], range: { snapshot: ['2030-06-01', '2030-06-07'] as [string, string] } }
  for (const [scope, words] of [[week, '168 hours would fit'], [{ ...week, dims: { snapshot: quarters } }, 'an hour of quarters is a step']] as const) {
    const view = drawnAs(arranged(scope), 'days', scope)
    const { on, of, whole } = stepping(view, scope, 'snapshot')
    expect([on?.every, of.map((one) => one.every), whole], words).toEqual(['day', ['day'], false])
    for (const step of ['1', 'hour', '.hour']) expect(settled({ ...view, every: { snapshot: step } }, scope).every, `${step} is not taken`).toEqual({})
  }
  expect(tileOf(settled({ ...drawnAs(arranged(YEAR), 'days', YEAR), every: { snapshot: '.weekday' } }, YEAR), YEAR)).toMatchObject({ x: 'snapshot.weekday', y: 'snapshot.hour', every: {} })
})

test('a time is drawn by a part of it once a reader says so, and never by itself', () => {
  const { on, of } = stepping(arranged(YEAR), YEAR, 'snapshot')
  expect(of.map((one) => one.every), 'the months of one year come again in no other').toEqual(['day', 'week', 'month', 'quarter', '.hour', '.weekday'])
  expect(on!.every).toBe('day')
  const view = settled({ ...arranged(YEAR), every: { snapshot: '.hour' }, over: { bus: 'sum', snapshot: 'max' } }, YEAR)
  expect(tileOf(view, YEAR)).toMatchObject({ mark: 'line', x: 'snapshot.hour', every: {}, over: { bus: 'sum', snapshot: 'max' } })
  const many = { ...YEAR, cases: Array.from({ length: 20 }, (_, at) => `case ${at}`), entry: entryOf('primal.p', ['snapshot', 'bus']) }
  const crowd = settled({ ...arranged(many), x: 'snapshot', color: 'bus', facet: 'scenario' }, many)
  expect(every(crowd, many)).toEqual({ snapshot: 'month' })
  const decade = { ...YEAR, dims: { ...DIMS, snapshot: { ...DIMS.snapshot!, labels: Array.from({ length: 3652 }, (_, at) => new Date(Date.UTC(2030, 0, 1 + at)).toISOString().slice(0, 19)) } } }
  const coloured = settled({ ...arranged(decade), x: 'bus', color: 'snapshot', mark: 'bar' }, decade)
  expect(tileOf(coloured, decade), 'though ten years are too many colours, and seven weekdays are not').toMatchObject({ color: 'snapshot', every: { snapshot: 'year' } })
})

test('a tile of parts comes back from its address and from its dashboard', () => {
  const [year, price] = [YEAR, { ...YEAR, entry: entryOf('dual.balance', ['snapshot', 'bus'], 'mean') }]
  const some: [View, Scope][] = [
    [drawnAs(arranged(price), 'days', price), price],
    [settled({ ...drawnAs(arranged(price), 'days', price), every: { snapshot: '.weekday' } }, price), price],
    [settled({ ...arranged(year), every: { snapshot: '.hour' } }, year), year],
    [settled({ ...arranged(price), x: 'bus', color: 'snapshot', facet: 'scenario', mark: 'cells', every: { snapshot: '.hour' }, over: {} }, price), price],
  ]
  for (const [view, scope] of some) {
    expect(viewIn(toParams(paramsOf(view, scope, scope.cases))).view, 'the address').toEqual(view)
    const back = viewOf(tileOf(view, scope), [], 'scenario').view
    expect(tileOf(settled({ ...back, show: view.show }, scope), scope), 'the dashboard').toEqual(tileOf(view, scope))
  }
  expect(followingFilters({ ...tileOf(some[2]![0], year), at: { snapshot: ['a'], scenario: ['base'] } }, [{ column: 'snapshot', pick: 'many' }]).at, 'a filter of the time it is part of').toEqual({ scenario: ['base'] })
})

test('a column of a view that ends in .hour is a column like any other', () => {
  const tile = tileOf(drawnAs(arranged(YEAR), 'days', YEAR), YEAR)
  expect([stepOf(tile, 'snapshot.hour'), stepOf({ ...tile, show: null, view: 'v' }, 'snapshot.hour')]).toEqual(['.hour', undefined])
})

test('a range that is all of it is none', () => {
  expect(ranged(YEAR, 'snapshot', '2030-01-01', '2030-12-31').range).toEqual({})
  expect(ranged(YEAR, 'snapshot', '2030-01-01', '2030-12-30').range).toEqual({ snapshot: ['2030-01-01', '2030-12-30'] })
  expect(ranged(YEAR, 'snapshot', '2031-01-01', '2031-02-01').range, 'and so is one that nothing is in').toEqual({})
})

test('peaks do not stack, because they are at other times', () => {
  const view = settled({ ...arranged(YEAR), mark: 'area', every: { snapshot: 'day' }, over: { bus: 'sum', snapshot: 'max' } }, YEAR)
  expect(view.mark).toBe('line')
})

test('a scale has the steps that are longer than from one label to the next, and a sweep has none', () => {
  const view = arranged(YEAR)
  expect(stepping(view, YEAR, 'snapshot').of.map((step) => step.every), 'an hour is a label').toEqual(['day', 'week', 'month', 'quarter', '.hour', '.weekday'])
  const many = { ...P, dims: { ...DIMS, year: { ...DIMS.year!, labels: Array.from({ length: 30 }, (_, at) => 2020 + at) } } }
  expect(stepping(arranged(many), many, 'year').of, 'each year is a solve of its own').toEqual([])
})

test('a scale that is drawn label by label has nothing to put together', () => {
  expect(settled({ ...arranged(P), over: { hour: 'max' } }, P).over).toEqual({})
})

test('a range of numbers is written as numbers', () => {
  const scope: Scope = { ...P, range: { hour: ['6', '17'] } }
  expect(tileOf(arranged(scope), scope).range).toEqual({ hour: [6, 17] })
})

test('a time without a zone is the time that is written', () => {
  expect([moment('2030-06-01T05:00:00'), moment('2030-06-01')]).toEqual([Date.UTC(2030, 5, 1, 5), Date.UTC(2030, 5, 1)])
})
