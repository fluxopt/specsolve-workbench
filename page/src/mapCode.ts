/** The file of a map, which has the marks of `map.tsx` and the same functions for what the library has no mark for. */
import { version } from '../node_modules/world-atlas/package.json'
import type { Cell, Row } from './api'
import { placed, sizeOf } from './chart'
import { filled, hex, indented, list, literal, object, of, pairs, quoted, round } from './code'
import { coloured, inked, numbers, paneled, ramped, SHADE, sized, THEME, type Asked, type Part, type Plan } from './figure'
import { thick } from './flows'
import { laid } from './map'
import outlines from './outlines.ts?raw'

/** The function *name* of `outlines.ts`, as it is written there. */
const outline = (name: string) =>
  outlines
    .split(/\n\n(?=\/\*\*)/)
    .find((one) => one.includes(`export function ${name}(`))!
    .replace('export ', '')
    .trimEnd()

const ground = ['land', 'borders'].map((name) => `geoShape([${name}], { key: () => '${name}', projection: () => projection, ${name === 'land' ? 'fill: LAND' : 'stroke: SHORE, strokeWidth: 1'} })`)
const PIXELS = 'projection: () => geoIdentity()'

export function mapCode(plan: Plan, { table, labels }: Asked): Part {
  const { frame, tile, panels, value, unsorted, isRate, widest, kinds, colour, seen } = plan
  const { x, to, facet } = tile
  const { stops, around } = placed(frame, unsorted, table.places!, labels)
  const shown = panels.map((panel) => laid({ frame, rows: facet === null ? plan.rows : plan.rows.filter((row) => row[facet] === panel), places: table.places!, stops, around }, ...seen.chart))
  const places = new Map<string, [number, number]>()
  /** What a place is called in the file: its name, or if another place has it too, the name with a number. */
  const called = (name: string, at: [number, number]) => {
    for (let count = 1; ; count++) {
      const one = count === 1 ? name : `${name} ${count}`
      if (!places.has(one)) places.set(one, at)
      if (places.get(one)!.join() === at.join()) return one
    }
  }
  for (const { name, at } of stops) called(name, at)
  const side = [facet, x, to, value].includes('side') ? 'beside' : 'side'
  const inPanel = (panel: Cell) => facet !== null && { [facet]: panel }
  const rows = panels.flatMap((panel, nth): Row[] => {
    const { spots, arrows } = shown[nth]!
    if (to !== null) return arrows.map((one) => ({ ...inPanel(panel), [x!]: called(one.ends[0], one.from), [to]: called(one.ends[1], one.to), [value]: one.amount, [side]: one.side }))
    return spots.flatMap(({ name, at, parts }) => {
      const some = parts.filter(({ amount }) => amount !== 0)
      return (some.length > 0 ? some : parts.slice(0, 1)).map((part) => ({ ...inPanel(panel), [x!]: called(name, at), ...(tile.color !== null && { [tile.color]: part.kind }), [value]: part.amount }))
    })
  })
  const used = [facet, x, to, tile.color, value, to === null ? null : side].filter((one) => one !== null)
  const names = panels.flatMap((panel, nth) => {
    const own = facet === null ? [] : [literal(panel)]
    return shown[nth]!.named.map(({ name, at, off }) => `[${[...own, quoted(called(name, at)), ...off.map(round)].join(', ')}]`)
  })

  const isZero = rows.some((row) => row[value] === 0)
  const amount = of(value)
  const fill = isRate ? `colour(${amount})` : rows.some((row) => (row[value] as number) < 0) ? `${amount} < 0 ? BELOW : ABOVE` : 'ABOVE'
  const [some, width] = facet === null ? ['rows', 'WIDTH'] : ['some', 'wide']
  const wide = isRate ? 'WIDE' : `Math.max(1.5, (WIDEST * Math.abs(${amount})) / MOST)`
  const arrowed = `const arrows = ${some}.map((row) => ({
  ...arrow(at(${of(x!)}), at(${of(to ?? '')}), ${wide}, ${of(side)}),
  fill: ${fill},
}))`
  const circles = `const circles = ${some}.map((row) => (${object({
      type: "'Point' as const", coordinates: `PLACES.get(${of(x!)})!`, key: of(x!),
      radius: isRate ? 'RADIUS' : isZero ? `${amount} === 0 ? 3 : WIDEST * Math.sqrt(Math.abs(${amount}) / MOST)` : `WIDEST * Math.sqrt(Math.abs(${amount}) / MOST)`,
      fill: isZero && !isRate ? `${amount} === 0 ? LAND : ${fill}` : fill,
      stroke: isRate ? 'FIELD' : isZero ? `${amount} === 0 ? FIELD : LAND` : 'LAND',
  })}))` // prettier-ignore
  const pies = `const pies = [...Map.groupBy(${some}, (row) => ${of(x!)})].map(([name, parts]) => {
  const [x, y] = at(name)
  const together = parts.reduce((sum, row) => sum + ${amount}, 0)
  const radius = WIDEST * Math.sqrt(together / MOST)
  if (parts.length === 1) return geoShape([{ type: 'Point', coordinates: [x, y] }], { id: name, key: () => name, ${PIXELS}, r: together === 0 ? 3 : radius, fill: together === 0 ? LAND : COLORS.get(${of(tile.color ?? '').replace('row', 'parts[0]!')})!, stroke: together === 0 ? FIELD : LAND, strokeWidth: 1.5 })
  let done = 0
  const slices = parts.map((row) => ({ ...slice(x, y, radius, done, (done += ${amount} / together)), key: ${of(tile.color ?? '')}, fill: COLORS.get(${of(tile.color ?? '')})! }))
  return geoShape(slices, { id: name, key: 'key', ${PIXELS}, fill: (one) => one.fill, stroke: LAND, strokeWidth: 1 })
})`
  const marks = [
    ...ground,
    ...(to !== null
      ? [
          `geoShape(arrows, { key: (_, { index }) => index, ${PIXELS}, fill: (one) => one.fill, stroke: ${isRate ? 'FIELD' : 'LAND'}, strokeWidth: 1 })`,
          "geoShape([...PLACES].map(([key, coordinates]) => ({ type: 'Point' as const, coordinates, key })), { key: 'key', projection: () => projection, r: 3, fill: FIELD, stroke: LAND, strokeWidth: 1.5 })",
        ]
      : tile.color !== null
        ? ['...pies']
        : [`geoShape(circles, { key: 'key', projection: () => projection, r: 'radius', fill: (one) => one.fill, stroke: (one) => one.stroke, strokeWidth: ${isRate ? 1 : 1.5} })`]),
    "text(names, { key: 'name', x: 'x', y: 'y', text: 'name', fontSize: 11, fill: INK })",
  ]
  const spec = object({
    marks: list(marks),
    scales: `{ x: { scale: scaleLinear().domain([0, ${width}]), axis: false }, y: { scale: scaleLinear().domain([HEIGHT, 0]), axis: false } }`,
    guides: 'false', margin: '0', theme: THEME,
  }) // prettier-ignore
  return {
    imports: [`import atlas from 'npm:world-atlas@${version}/countries-50m.json' with { type: 'json' }`],
    settings: [
      ...sized(plan),
      ...inked(),
      '/** The colour of the land, and of its shores and borders. */',
      `const [LAND, SHORE] = ['${hex('var(--land)')}', '${hex('var(--shore)')}']`,
      '',
      ...(isRate ? ramped(plan) : tile.color !== null ? coloured(kinds.map((kind) => [String(kind), colour(String(kind))])) : ['/** The colour of what is above zero, and of what is below it. */', `const [ABOVE, BELOW] = ['${hex('var(--blue)')}', '${hex('var(--orange)')}']`]),
      ...(isRate
        ? to === null
          ? ['/** The radius of a circle, in pixels. */', `const RADIUS = ${round(Math.min(11, widest))}`]
          : ['/** The width of an arrow, in pixels. */', `const WIDE = ${thick(frame, 0)}`]
        : [`/** ${to === null ? 'The radius of the largest circle' : 'The width of the widest arrow'}, in pixels, and the number that it stands for. */`, `const [WIDEST, MOST] = [${round(to === null ? widest : thick(frame, sizeOf(frame)))}, ${sizeOf(frame)}]`]),
      '/** How far every place is from the edges of the map, in pixels, at least. */',
      `const ROOM = ${round(widest + 6)}`,
      ...paneled(plan),
      '/** Where each place is, in degrees east and north. The map shows the part of the globe that has them all. */',
      `const PLACES = new Map<string, [number, number]>${pairs([...places].map(([name, [east, north]]) => [quoted(name), `[${Number(east.toFixed(5))}, ${Number(north.toFixed(5))}]`])).replace('new Map', '')}`,
      `/** Where the middle of each name is${facet === null ? '' : ' in each chart'}, in pixels to the right of its place and under it. */`,
      `const NAMES: [${facet === null ? '' : '(typeof PANELS)[number][0], '}string, number, number][] = ${filled(names)}`,
    ],
    charted: [
      '/** The land and the borders of the countries, from Natural Earth. */',
      'const land = feature(atlas, atlas.objects.land)',
      'const borders = mesh(atlas, atlas.objects.countries)',
      '',
      outline('flat'),
      '',
      ...(to !== null ? [outline('arrow'), ''] : tile.color !== null ? [outline('slice'), ''] : []),
      ...(isRate ? [...SHADE.slice(0, -1), 'const colour = scaleSequential(shade).domain([LOWEST, HIGHEST]).clamp(true)', ''] : []),
      `/** The map${facet === null ? '' : ' of one label'}. Each mark takes more options than it has here: https://tanstack.com/charts/v1/docs/reference/chart-spec */`,
      ...(facet === null
        ? ['const chart = () => {']
        : ['const chart = (panel: (typeof PANELS)[number][0]) => {', `  const some = rows.filter((row) => ${of(facet)} === panel)`]),
      `  const projection = flat([...PLACES.values()], ${width}, HEIGHT, ROOM)`,
      '  const at = (name: string) => projection(PLACES.get(name)!)!',
      `  const names = NAMES${facet === null ? '' : '.filter(([of]) => of === panel)'}.map(([${facet === null ? '' : ', '}name, right, down]) => ({ name, x: at(name)[0] + right, y: at(name)[1] + down }))`,
      `  ${indented(to !== null ? arrowed : tile.color !== null ? pies : circles)}`,
      `  return defineChart(${indented(spec)})`,
      '}',
    ],
    appended: [
      `/** ${to === null ? 'What is drawn at each place, the largest at the bottom' : `What runs from where to where, the widest at the bottom. With 1 as its ${side} an arrow is on the right of its way, with -1 on the left, and with 0 in the middle`}. */\nfunction numbers() {\n${numbers({ rows, lines: [] }, rows, used)}\n}`,
    ],
    halo: 'LAND',
  }
}
