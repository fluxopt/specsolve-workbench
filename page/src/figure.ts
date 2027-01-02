/**
 * A chart as a TypeScript file of its own, for a paper or another page: what `chart.tsx` gives TanStack Charts for it, as
 * code, with the numbers at the end. Run, it draws the same picture as an SVG, and every option is there to be changed.
 *
 * What is drawn, in which order and in what colour is what `chart.tsx` has decided. How large it is, and where its legend
 * and its axes stand, is read from the screen. The file is written for the one chart, so that all that is in it is about it.
 */
import font from '@fontsource-variable/instrument-sans/files/instrument-sans-latin-wght-normal.woff2?url'

import { version } from '../node_modules/@tanstack/charts/package.json'
import { version as geo } from '../node_modules/d3-geo/package.json'
import { version as shape } from '../node_modules/d3-shape/package.json'
import { version as topojson } from '../node_modules/topojson-client/package.json'
import type { Cell, Labels, Row, Tile } from './api'
import { heading, isDotted, laidOut, legendOf, measured, reachOf, shade, sizeOf, ticksOf, type Drawable, type Frame } from './chart'
import { filled, hex, indented, inside, isName, list, literal, object, of, pairs, quoted, round } from './code'
import { isIn } from './lines'
import { stepOf } from './steps'

/** More labels than this are at the end of the file, with the numbers. */
const MANY = 40

/** What a file may need, and where it is from or what it does. It has those alone that its chart names. */
const IMPORTS: [string, string][] = [
  ...['areaY', 'barX', 'barY', 'cell', 'defineChart', 'dot', 'group', 'lineY', 'link', 'rect', 'ruleX', 'ruleY', 'text'].map((name): [string, string] => [name, `npm:@tanstack/charts@${version}`]),
  ...Object.entries({ scaleBand: 'band', scaleLinear: 'linear', scaleOrdinal: 'ordinal', scalePoint: 'point', scaleUtc: 'time' }).map(([name, of]): [string, string] => [name, `npm:@tanstack/charts@${version}/scales/${of}`]),
  ['d3Curve', `npm:@tanstack/charts@${version}/d3/shape`],
  ['geoShape', `npm:@tanstack/charts@${version}/geo`],
  ['sankeyDiagram', `npm:@tanstack/charts@${version}/network/sankey`],
  ['createChartScene', `npm:@tanstack/charts@${version}/scene`],
  ['renderChartSvg', `npm:@tanstack/charts@${version}/svg`],
  ['formatHex', 'npm:culori@4.0.2'],
  ['interpolate', 'npm:culori@4.0.2'],
  ['scaleSequential', 'npm:d3-scale@4.0.2'],
  ['curveBumpX', `npm:d3-shape@${shape}`],
  ...['geoAzimuthalEqualArea', 'geoCentroid', 'geoCircle', 'geoDistance', 'geoIdentity'].map((name): [string, string] => [name, `npm:d3-geo@${geo}`]),
  ...['feature', 'mesh'].map((name): [string, string] => [name, `npm:topojson-client@${topojson}`]),
]
const HELPERS: [string, string][] = [
  ['tick', `/** A number at an axis: in full under 10,000, and compact above. */
const tick = (value: number) =>
  new Intl.NumberFormat('en', { signDisplay: 'negative', ...(Math.abs(value) < 10_000 ? { maximumFractionDigits: 3 } : { notation: 'compact', maximumFractionDigits: 1 }) }).format(value)`],
  ['quantity', `/** A number in the chart, with as many decimals as tell apart values of its size. */
function quantity(value: number) {
  const size = Math.abs(value)
  const digits = Number.isInteger(value) || size < 1e-9 || size >= 1000 ? 0 : size >= 10 ? 2 : size >= 1 ? 3 : 4
  return new Intl.NumberFormat('en', { minimumFractionDigits: digits, maximumFractionDigits: digits, signDisplay: 'negative' }).format(value)
}`],
  ['brief', `/** A number in the chart, where there is room for few digits. */
const brief = (value: number) =>
  new Intl.NumberFormat('en', value < 10_000 ? { maximumSignificantDigits: 4 } : { notation: 'compact', maximumFractionDigits: 1 }).format(value)`],
  ['LEVEL', `/** A line that goes up or down at one place, and is level up to the next. */
const LEVEL = {
  line: (points: readonly (readonly [number, number])[]) => points.map(([x, y], at) => (at === 0 ? \`M\${x},\${y}\` : \`V\${y}H\${x}\`)).join(''),
  area: () => '',
}`],
  ['pieces', `/** A line over bars that each have a name: a piece of it at each, no wider than *most*. */
const pieces = (most: number) => ({
  line: (points: readonly (readonly [number, number])[]) => {
    const apart = points.slice(1).map(([x], at) => x - points[at]![0])
    const half = Math.min(most, 0.8 * Math.min(...apart, 60)) / 2
    return points.map(([x, y]) => \`M\${x - half},\${y}H\${x + half}\`).join('')
  },
  area: () => '',
})`],
  ['escaped', `const escaped = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;')`],
] // prettier-ignore

export interface Asked {
  tile: Tile
  table: Drawable
  labels: Labels
  compared: string
  /** The name of the file that it will be. */
  file: string
  /** What it is of and where it is from, a line each. */
  about: string[]
  /** Where the chart is on screen. */
  drawn: HTMLElement
}

/** What every part of the file asks of the chart. */
function planned({ tile: asked, table, labels, compared, drawn }: Asked) {
  const { frame, rows, sorted, panels } = laidOut(asked, table, labels, compared)
  const { tile, columns, along, value } = frame
  const isCells = tile.mark === 'cells'
  const isBar = tile.mark === 'bar' || tile.mark === 'grouped'
  return {
    ...frame, frame, panels, isCells, isBar,
    /** The rows as they came. */
    unsorted: rows,
    rows: tile.facet === null ? sorted : panels.flatMap((panel) => sorted.filter((row) => row[tile.facet!] === panel)),
    /** Whether each label has a place of its own along the axis. Else it is a number, a time or a duration, which is its own place. */
    isPlaced: isCells || isBar || (columns[along] === 'text' && !tile.duration),
    /** The columns that are drawn by. */
    used: [...new Set([tile.facet, isCells ? tile.y : tile.color, along, value].filter((one) => one !== null))],
    seen: seen(drawn, frame),
  } // prettier-ignore
}
export type Plan = ReturnType<typeof planned>

const attribute = (node: Element | null, name: string) => Number(node?.getAttribute(name))

/** Where the chart in *box* has what, in pixels from the left of its panels and the top of its legend. */
function seen(box: HTMLElement, frame: Frame) {
  const panels = box.querySelector<HTMLElement>('.panels')
  const svg = panels?.querySelector<SVGSVGElement>('svg.ts-chart')
  if (!panels || !svg) throw new Error('The file is of a chart that is on screen. Show the chart of this tile in place of its table.')
  const legend = box.querySelector('.legend, .scale')
  const [left, top] = [panels.getBoundingClientRect().x, (legend ?? panels).getBoundingClientRect().y]
  const brush = document.createElement('canvas').getContext('2d')!
  /** The line that letters stand on, of which a browser says the top alone. */
  const base = (rect: DOMRect, of: Element) => {
    const { fontWeight, fontSize, fontFamily } = getComputedStyle(of)
    brush.font = `${fontWeight} ${fontSize} ${fontFamily}`
    return rect.y + Math.round(brush.measureText('x').fontBoundingBoxAscent)
  }
  const words = (of: Element, from: number, to: number) => {
    const range = document.createRange()
    range.setStart(of, from)
    range.setEnd(of, to)
    const rect = range.getBoundingClientRect()
    return { x: round(rect.x - left), y: round(base(rect, of) - top) }
  }
  const part = (key: string) => svg.querySelector(`[data-ts-key="${key}"]`)
  const [width, height] = [svg.viewBox.baseVal.width, svg.viewBox.baseVal.height]
  const [right, low, high] = [attribute(part('x-axis'), 'x2'), attribute(part('y-axis'), 'y1'), attribute(part('y-axis'), 'y2')]
  const [x, y] = [attribute(part('y-axis'), 'x1'), attribute(part('x-axis'), 'y1')]
  const [under, beside] = [part('x-label'), part('y-label')]
  return {
    width: panels.getBoundingClientRect().width,
    across: getComputedStyle(panels).gridTemplateColumns.split(' ').length,
    chart: [width, height] as const,
    top: panels.getBoundingClientRect().y - top,
    margin: { top: Math.min(low, high), right: width - right, bottom: height - y, left: x },
    /** How far the titles of the axes are from them. */
    under: under && round(base(under.getBoundingClientRect(), under) - svg.getBoundingClientRect().y - y),
    beside: beside && round(x - attribute(beside, 'x')),
    legend: [...box.querySelectorAll('.legend li:not(.note)')].map((one, at) => {
      const mark = one.querySelector('.dot, svg')?.getBoundingClientRect()
      const name = one.lastElementChild!
      const kind = legendOf(frame)[at]
      return { kind, line: frame.lines[at - legendOf(frame).length], mark: mark && { x: mark.x - left, y: mark.y - top, width: mark.width, height: mark.height }, ...words(name, name.childNodes.length - 1, name.childNodes.length) }
    }),
    scale: [...box.querySelectorAll('.scale > i')].map((ramp) => {
      const [of, rect] = [ramp.parentElement!, ramp.getBoundingClientRect()]
      const at = [...of.childNodes].indexOf(ramp)
      return { x: rect.x - left, y: rect.y - top, width: rect.width, height: rect.height, from: words(of, 0, at), to: words(of, at + 1, of.childNodes.length) }
    }),
    /** What is said of sizes and of the unit, and the circle, the line or the colour that is before it. */
    notes: [...box.querySelectorAll('.sizes > span, p.scale')].map((one) => {
      const mark = one.querySelector('b, .dot')
      const rect = mark?.getBoundingClientRect()
      return { says: one.textContent!, mark: rect && { kind: mark!.className, x: rect.x - left, y: rect.y - top, width: rect.width, height: rect.height }, ...words(one, mark ? 1 : 0, one.childNodes.length) }
    }),
  }
}

/** The row of a table by its column, as a channel of a mark: its name, where the scale has the same kind of label. */
const text = ({ columns, rows, lines }: Plan, column: string) =>
  columns[column] === 'text' && [rows, ...lines.map((one) => one.rows)].every((some) => some.every((row) => typeof row[column] === 'string')) ? quoted(column) : `(row) => String(${of(column)})`

/** Where a row is along the axis. */
function position(plan: Plan): string {
  const { columns, along, steps, isPlaced } = plan
  if (isPlaced) return text(plan, along)
  if (columns[along] !== 'time') return quoted(along)
  return /T[^Z+]*$/.test(String(steps[0])) ? `(row) => new Date(\`\${${of(along)}}Z\`)` : `(row) => new Date(${of(along)})`
}

/** The labels along *column* and how those of them are called that the axis names. */
function banded({ frame, columns }: Plan, column: string, labels: Cell[], most: number, name: string) {
  const isNumber = columns[column] === 'number'
  const ticks = [...ticksOf(frame, column, labels, most)].map(([one, says]) => [isNumber && name === '' ? one : quoted(one), quoted(says)] as const)
  return { labels: filled(labels.map((one) => quoted(String(one)))), ticks: pairs(ticks), isLong: labels.length > MANY }
}

/** How large the figure is. */
export const sized = ({ tile, panels, seen }: Plan) => [
  `/** The width of the figure, and the height of ${panels.length > 1 ? 'each chart in it' : 'the chart in it'}, in pixels, of which an inch has 96. */`,
  `const [WIDTH, HEIGHT] = [${round(seen.width)}, ${round(seen.chart[1])}]`,
  ...(tile.facet === null ? [] : ['/** How many charts are beside each other, and how far apart they are. */', `const [ACROSS, GAP] = [${seen.across}, 18]`]),
]
/** What it is written in. */
export const inked = () => [
  "const FONT = \"'Instrument Sans', Arial, Helvetica, sans-serif\"",
  '/** The colour of the letters and the axes, of what is at the side, and of the paper. */',
  `const [INK, FIELD, PAPER] = ['${hex('var(--ink)')}', '${hex('var(--field)')}', '${hex('var(--bg)')}']`,
]
/** The colours of numbers that have a shade. */
export function ramped({ frame, low, high, around }: Plan): string[] {
  const size = sizeOf(frame)
  const stops = around ? [-size, -size / 2, 0, size / 2, size] : [low, (low + high) / 2, high]
  return [
    '/** The colours from the lowest number to the highest, and which those are. */',
    `const COLORS = [${stops.map((one) => `'${hex(shade(frame, one))}'`).join(', ')}]`,
    `const [LOWEST, HIGHEST] = [${(around ? [-size, size] : [low, high]).join(', ')}]`,
  ]
}
export const SHADE = ['/** The colour of a number, from 0 for the lowest to 1 for the highest. */', "const ramp = interpolate(COLORS, 'oklab')", 'const shade = (share: number) => formatHex(ramp(share))', '']
/** The label of each panel and its name. */
export const paneled = (plan: Plan) =>
  plan.tile.facet === null ? [] : ['/** The label of each chart, and what stands over it. */', `const PANELS: [${typesOf(plan, plan.tile.facet)}, string][] = ${list(plan.panels.map((one) => `[${literal(one)}, ${quoted(heading(plan.tile.facet!, { [plan.tile.facet!]: one }, plan.tile))}]`))}`]
export const coloured = (colours: [string, string][]) => ['/** The colour of each label, in the order that they are drawn in. */', `const COLORS = ${pairs(colours.map(([one, css]) => [quoted(one), `'${hex(css)}'`]))}`]
export const THEME = "{ foreground: INK, muted: INK, grid: INK, background: 'transparent' }"

/** What somebody would change first, each by a name of its own. */
function settings(plan: Plan): string[] {
  const { frame, tile, lines, kinds, colour, isCells, isPlaced, sideways, along, steps, down, columns, seen } = plan
  const at = banded(plan, along, steps, sideways ? 40 : isPlaced ? 12 : 8, isPlaced ? 'STEPS' : '')
  const beside = isCells ? banded(plan, tile.y!, down, 40, 'DOWN') : null
  const series = tile.color === null || isCells ? legendOf(frame).map(({ kind }) => kind) : kinds.map(String)
  const { margin } = seen
  return [
    ...sized(plan),
    '/** The room around each plot, as it is on the page. Of a side that is left out the library finds it, as for larger letters. */',
    `const MARGIN = ${object(Object.fromEntries(Object.entries(margin).map(([side, one]) => [side, round(one)])))}`,
    ...inked(),
    '',
    ...(isCells ? ramped(plan) : coloured(series.map((kind) => [kind, colour(kind)]))),
    ...(lines.length > 0 ? ['/** The lines over the chart, and how each is dashed. */', `const LINES = new Map<string, string | undefined>(${list(lines.map(({ name, dash }) => `[${quoted(name)}, ${dash ? quoted(dash) : 'undefined'}]`))})`] : []),
    ...paneled(plan),
    ...(isPlaced ? ['/** The labels along the axis, in order, and the names of those that it has a name for. */', `const STEPS = ${at.isLong ? 'steps()' : at.labels}`] : []),
    ...(isPlaced || (columns[along] === 'number' && !tile.duration) ? [...(isPlaced ? [] : ['/** The steps that the axis has a name for. */']), `const TICKS = ${at.ticks}`] : []),
    ...(beside ? ['/** The same of the labels down the side. */', `const DOWN = ${beside.labels}`, `const DOWN_TICKS = ${beside.ticks}`] : []),
    '',
    '/** How the axes look. All of it is what the library does of itself, to be changed here. */',
    'const AXIS = {',
    '  line: { strokeOpacity: 0.28, strokeWidth: 1 },',
    '  ticks: { size: 4, padding: 4, line: { strokeOpacity: 0.28, strokeWidth: 1 } },',
    `  tickLabels: { fontSize: ${seen.chart[0] < 360 ? 10 : 11}, fontWeight: 400, opacity: 0.68, rotate: 0 },`,
    '}',
    'const LABEL = { fontSize: 11, fontWeight: 600, opacity: 0.76 }',
    ...(isCells ? [] : ['const GRID = { strokeOpacity: 0.11, strokeWidth: 1 }']),
  ] // prettier-ignore
}

/** The marks of the chart over the rows *some*, as `define` of `chart.tsx` has them. */
function marked(plan: Plan, some: string): string[] {
  const { frame, tile, columns, along, value, lines, steps, sideways, isBar, isCells } = plan
  const mark = (name: string, rows: string, parts: Record<string, string | null>) => `${name}(${rows}, ${object({ key: 'key', ...parts })})`
  const amount = quoted(value)
  const x = position(plan)
  if (isCells) return [mark('cell', some, { x, y: text(plan, tile.y!), color: amount, inset: steps.length > 40 || stepOf(tile, tile.y!) === '.hour' ? '0' : '1' })]
  const color = tile.color === null ? `() => ${quoted(legendOf(frame)[0]!.kind)}` : text(plan, tile.color)
  const gap = { stroke: 'PAPER', strokeWidth: '2' }
  const zero = `${sideways ? 'ruleX' : 'ruleY'}([0], { stroke: FIELD })`
  const bars = (most: number, isStacked: boolean) => ({
    color, z: color, ...gap, maxThickness: String(most), radius: isStacked ? "{ end: 4, stack: 'outer' }" : '{ end: 4 }',
    layout: tile.mark === 'grouped' ? 'group({ scale: scaleBand<string>().domain([...COLORS.keys()]).padding(0.06) })' : null,
  }) // prettier-ignore
  if (sideways) {
    const named = ([['>=', 'start', '6'], ['<', 'end', '-6']] as const).filter(([side]) => plan.rows.some((row) => (row[value] as number) < 0 === (side === '<'))).map(([side, anchor, dx]) =>
      mark('text', `${some}.filter((row) => ${of(value)} ${side} 0)`, { x: amount, y: x, text: `(row) => quantity(${of(value)})`, anchor: quoted(anchor), dx, fill: 'INK', fontSize: '12' }),
    ) // prettier-ignore
    return [mark('barX', some, { x: amount, y: x, ...bars(24, tile.mark !== 'grouped') }), ...(tile.color === null ? named : []), zero]
  }
  const isNamed = isBar && columns[along] === 'text'
  const own = { z: '() => name', key: `(row) => String(${of(along)})` }
  const shape = { x, y: amount, ...own, curve: isNamed ? `pieces(${tile.mark === 'bar' ? 44 : 'Infinity'})` : null }
  const over =
    lines.length === 0 ? [] : [
      `...[...LINES].flatMap(([name, dash]) => {
  const some = line(name)${tile.facet === null ? '' : `.filter((row) => ${of(tile.facet)} === panel)`}
  return ${list([
    ...(tile.mark === 'line' ? [] : [mark('lineY', 'some', { ...shape, stroke: 'PAPER', strokeWidth: '5' })]),
    mark('lineY', 'some', { ...shape, stroke: 'INK', strokeWidth: '2', strokeDasharray: 'dash' }),
    ...(steps.length === 1 && !isNamed ? [mark('dot', 'some', { x, y: amount, ...own, fill: 'INK', r: '4', ...gap })] : []),
  ]).replaceAll('\n', '\n  ')}
})`,
    ] // prettier-ignore
  if (isBar) return [mark('barY', some, { x, y: amount, ...bars(40, tile.mark === 'bar') }), ...over, zero]
  if (tile.duration) return [mark('lineY', `started(${some})`, { x, y: amount, color, z: color, strokeWidth: '2', curve: 'LEVEL' }), zero]
  if (tile.mark === 'line') return [mark('lineY', some, { x, y: amount, color, strokeWidth: '2' }), ...(isDotted(frame) ? [mark('dot', some, { x, y: amount, color, r: '4', ...gap })] : []), ...over, zero]
  const crossing = crossed(plan)
  const z = crossing.length === 0 ? color : `(row) => \`\${${seriesOf(plan)}} \${row[HALF]}\``
  return [mark('areaY', crossing.length === 0 ? some : `halved(${some})`, { x, y: amount, color, z, ...(crossing.length > 0 && { key: '(row) => `${key(row)} ${row[HALF]}`' }), fillOpacity: '0.9', stroke: 'PAPER', strokeWidth: steps.length > 100 ? '0.5' : '1.5' }), ...over, zero]
}

/** The label of a row that decides its colour. */
const seriesOf = (plan: Plan) => (plan.tile.color === null ? "''" : text(plan, plan.tile.color).startsWith('(') ? `String(${of(plan.tile.color)})` : of(plan.tile.color))

/** The labels of a stack that are above zero at one step and below it at another. */
function crossed({ tile, rows, panels, value }: Plan): string[] {
  const signs = new Map<string, Set<string>>()
  for (const row of rows) {
    const kind = tile.color === null ? '' : String(row[tile.color])
    const key = `${kind}|${Math.sign(row[value] as number)}`
    signs.set(key, (signs.get(key) ?? new Set()).add(String(tile.facet && row[tile.facet])))
  }
  const names = new Set(rows.map((row) => (tile.color === null ? '' : String(row[tile.color]))))
  return [...names].filter((one) => panels.some((panel) => signs.get(`${one}|1`)?.has(String(panel)) && signs.get(`${one}|-1`)?.has(String(panel))))
}

/** The function that gives TanStack Charts one chart of the figure. */
function charted(plan: Plan): string[] {
  const { frame, tile, along, beyond, sideways, isCells, isPlaced, columns, durationUnit, seen } = plan
  const some = tile.facet === null ? 'rows' : 'some'
  const title = (text: string, offset: string | null) => (text && offset ? `{ ...LABEL, text: ${quoted(text)}, offset: ${offset} }` : null)
  const axis = (ticks: string | null, label: string | null) => object({ '...AXIS': '...AXIS', ticks: ticks && `{ ...AXIS.ticks, ${ticks} }`, label })
  const band = (labels: string, ticks: string) =>
    object({ scale: `scaleBand<string>().domain(${labels}).padding(${isCells ? 0 : 0.25})`, axis: axis(`values: [...${ticks}.keys()], format: (one: string) => ${ticks}.get(one)!`, null) })
  const { domain, nice } = reachOf(frame)
  const amounts = object({
    scale: `scaleLinear().domain([${domain.join(', ')}])`, nice: String(nice), grid: 'GRID',
    axis: axis('format: tick', title(measured(frame), sideways ? seen.under : seen.beside)),
  }) // prettier-ignore
  const steps =
    isPlaced && (isCells || plan.isBar) ? band('STEPS', 'TICKS')
    : isPlaced ? object({ scale: 'scalePoint<string>().domain(STEPS)', axis: axis(null, null) })
    : tile.duration ? object({ scale: 'scaleLinear', axis: axis('spacing: 70, format: tick', title(durationUnit, seen.under)) })
    : columns[along] === 'time' ? object({ scale: 'scaleUtc', axis: axis('spacing: 60', null) })
    : object({ scale: 'scaleLinear', axis: axis('values: [...TICKS.keys()], format: (one: number) => TICKS.get(one)!', null) }) // prettier-ignore
  const scales = isCells ? { x: steps, y: band('DOWN', 'DOWN_TICKS') } : sideways ? { x: amounts, y: steps } : { x: steps, y: amounts }
  const spec = object({
    marks: list(marked(plan, some)),
    scales: object(scales),
    color: isCells ? '{ scale: scaleSequential(shade).domain([LOWEST, HIGHEST]).clamp(true) }' : '{ scale: scaleOrdinal<string, string>().domain([...COLORS.keys()]).range([...COLORS.values()]) }',
    clip: String(beyond > 0),
    margin: 'MARGIN',
    theme: THEME,
  })
  const crossing = tile.mark === 'area' ? crossed(plan) : []
  const amount = isName(plan.value) ? plan.value : quoted(plan.value)
  return [
    ...(crossing.length === 0 ? [] : [
      '/** What is above zero here and below it there is two areas, or one would run across all that is stacked between them. */',
      `const CROSSING = ${filled(crossing.map(quoted))}`,
      'const HALF = Symbol()',
      `const halved = (some: typeof rows) =>
  some.flatMap((row) => {
    if (!CROSSING.includes(${seriesOf(plan)})) return [{ ...row, [HALF]: '' }]
    return [{ ...row, [HALF]: 'above', ${amount}: Math.max(${of(plan.value)}, 0) }, { ...row, [HALF]: 'below', ${amount}: Math.min(${of(plan.value)}, 0) }]
  })`,
      '',
    ]),
    ...(tile.duration ? [
      '/** Every curve starts at 0, with the number that it has first. */',
      `const started = (some: typeof rows) =>
  some.flatMap((row, at) => (at === 0 || ${seriesOf(plan)} !== ${seriesOf(plan).replace('row', 'some[at - 1]!')} ? [{ ...row, duration: 0 }, row] : [row]))`,
      '',
    ] : []),
    ...(isCells ? SHADE : []),
    '/** What tells a row from the others. */',
    `const key = (row: (typeof rows)[number]) => \`${plan.used.filter((one) => one !== tile.facet && one !== plan.value).map((one) => `\${${of(one)}}`).join(' ')}\``,
    '',
    `/** ${tile.facet === null ? 'The chart' : 'The chart of one label'}. Each mark, scale and axis takes more options than it has here: https://tanstack.com/charts/v1/docs/reference/chart-spec */`,
    ...(tile.facet === null ? [`const chart = () =>\n  defineChart(${indented(spec)})`] : [
      `const chart = (panel: ${typesOf(plan, tile.facet)}) => {`,
      `  const some = rows.filter((row) => ${of(tile.facet)} === panel)`,
      `  return defineChart(${indented(spec)})`,
      '}',
    ]),
  ] // prettier-ignore
}

/** What stands over the charts: the title of a tile, and the legend with each part where it is on screen. */
function headed({ frame, tile, isCells, isRate, seen }: Plan, lower: number): string[] {
  const at = (one: number) => round(one + lower)
  const words = (x: string, y: string, text: string) => `<text x="${x}" y="${at(Number(y))}">${text}</text>`
  const legend = seen.legend.map(({ kind, line, mark, x, y }) => {
    const color = `\${${kind && `COLORS.get(${quoted(kind.kind)})`}}`
    const before =
      !mark ? ''
      : line ? `<path d="M${round(mark.x)},${at(mark.y + mark.height / 2)}h${round(mark.width)}" stroke="\${INK}" stroke-width="2"${line.dash ? ` stroke-dasharray="${line.dash}"` : ''}/>`
      : `<rect x="${round(mark.x)}" y="${at(mark.y)}" width="${round(mark.width)}" height="${round(mark.height)}" rx="${Math.min(3, mark.height / 2)}" fill="${color}"/>` // prettier-ignore
    return before + words(x, y, inside(line ? line.name : kind!.name))
  })
  const scale = seen.scale.flatMap(({ x, y, width, height, from, to }) => [
    `<linearGradient id="ramp">\${Array.from({ length: 41 }, (_, at) => \`<stop offset="\${at / 40}" stop-color="\${shade(at / 40)}"/>\`).join('')}</linearGradient>`,
    `<g font-size="13" fill="${hex('var(--dim)')}">${words(from.x, from.y, '${quantity(LOWEST)}')}${words(to.x, to.y, `\${quantity(HIGHEST)}${inside(` ${frame.tile.unit}`.trimEnd())}`)}</g>`,
    `<rect x="${round(x)}" y="${at(y)}" width="${round(width)}" height="${round(height)}" rx="3" fill="url(#ramp)"/>`,
  ])
  const notes = seen.notes.map(({ says, mark, x, y }) => {
    const [middle, size] = mark ? [`cx="${round(mark.x + mark.width / 2)}" cy="${at(mark.y + mark.height / 2)}"`, mark.width] : ['', 0]
    const before =
      !mark ? ''
      : mark.kind === '' ? `<circle ${middle} r="${round(size / 2 - 0.75)}" fill="none" stroke="\${FIELD}" stroke-width="1.5"/>`
      : `<rect x="${round(mark.x)}" y="${at(mark.y)}" width="${round(size)}" height="${round(mark.height)}" rx="${mark.kind === 'dot' ? 3 : Math.min(1, mark.height / 2)}" fill="\${${says.startsWith('below') ? 'BELOW' : 'ABOVE'}}"/>` // prettier-ignore
    return before + words(x, y, inside(says))
  })
  return [...(tile.title ? [`<text x="0" y="16" font-size="15" font-weight="600">${inside(tile.title)}</text>`] : []), ...(isCells || isRate ? scale : legend), ...(notes.length > 0 ? [`<g font-size="13" fill="${hex('var(--dim)')}">${notes.join('')}</g>`] : [])]
}

/** The end of the file, which puts the charts on one sheet. */
function sheet(plan: Plan, halo?: string): string[] {
  const { tile, seen } = plan
  const lower = tile.title ? 28 : 0
  const top = round(seen.top + lower)
  return [
    '/** What stands over the charts, each part where it is on the page. */',
    `const HEAD = \`\n${headed(plan, lower).join('\n')}\``,
    '',
    ...(tile.facet === null
      ? [
          `const drawn = renderChartSvg(createChartScene(chart(), { width: WIDTH, height: HEIGHT }), { ariaLabel: ${quoted(tile.title || 'A chart')} })`,
          `const charts = \`<svg y="${top}" width="\${WIDTH}" height="\${HEIGHT}">\${drawn}</svg>\``,
          `const high = ${top} + HEIGHT`,
        ]
      : [
          'const wide = (WIDTH - GAP * (ACROSS - 1)) / ACROSS',
          'const charts = PANELS.map(([panel, name], at) => {',
          `  const [x, y] = [(at % ACROSS) * (wide + GAP), ${top} + Math.floor(at / ACROSS) * (HEIGHT + 32)]`,
          '  const drawn = renderChartSvg(createChartScene(chart(panel), { width: wide, height: HEIGHT }), { ariaLabel: name, idPrefix: `chart-${at}` })',
          '  return `<text x="${x}" y="${y + 15}" font-size="13.5" font-weight="600" fill="${INK}">${escaped(name)}</text>\\n<svg x="${x}" y="${y + 22}" width="${wide}" height="${HEIGHT}">${drawn}</svg>`',
          "}).join('\\n')",
          `const high = ${top} + Math.ceil(PANELS.length / ACROSS) * (HEIGHT + 32) - 10`,
        ]),
    'const figure = `<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${high}" viewBox="0 0 ${WIDTH} ${high}" font-family="${FONT}" font-size="14">',
    "<style>@font-face { font-family: 'Instrument Sans'; font-weight: 400 700; src: url(${font()}) }" + (halo ? `\n.ts-chart text { paint-order: stroke; stroke: \${${halo}}; stroke-width: 3px; stroke-linejoin: round }</style>` : '</style>'),
    '<rect width="100%" height="100%" fill="${PAPER}"/>',
    '<g fill="${INK}">${HEAD}</g>',
    '${charts}',
    '</svg>`',
    "Deno.writeTextFileSync(import.meta.filename!.replace(/\\.ts$/, '.svg'), figure)",
  ]
}

export const typesOf = ({ rows, lines }: Pick<Plan, 'rows' | 'lines'>, column: string) =>
  [...new Set([...rows, ...lines.flatMap((one) => one.rows)].map((row) => row[column] ?? null).map((one) => (one === null ? 'null' : typeof one)))].sort().reverse().join(' | ') // prettier-ignore

/** What a function of the file does that gives *rows* as objects, of which the file has the numbers alone. */
export function numbers(plan: Pick<Plan, 'rows' | 'lines'>, rows: Row[], columns: string[]): string {
  const row = (one: Row) => `    [${columns.map((column) => literal(one[column] ?? null)).join(', ')}],`
  return [
    `  const some: [${columns.map((column) => typesOf(plan, column)).join(', ')}][] = [`,
    ...rows.map(row),
    '  ]',
    `  return some.map((one) => (${object(Object.fromEntries(columns.map((column, at) => [column, `one[${at}]`])))}))`,
  ].join('\n')
}

/** The numbers, which are the long part. */
function appended(plan: Plan): string[] {
  const { rows, lines, used, tile, along, value, steps, isPlaced, panels } = plan
  const own = [...new Set([tile.facet, along, value].filter((one) => one !== null))]
  const over = (some: Row[]) => panels.flatMap((panel) => some.filter((row) => isIn(row, tile.facet, panel)).map((row) => ({ ...(tile.facet && { [tile.facet]: panel }), [along]: row[along] ?? null, [value]: row.value ?? null })))
  return [
    `/** The numbers that are drawn: ${used.join(', ').replaceAll('*/', '* /')}. What is stacked is stacked in their order. */`,
    `function numbers() {\n${numbers(plan, rows, used)}\n}`,
    ...(lines.length === 0 ? [] : [
      '',
      '/** The numbers of a line over the chart. */',
      'function line(name: string) {',
      `  const all: Record<string, [${own.map((column) => typesOf(plan, column === value ? 'value' : column)).join(', ')}][]> = {`,
      ...lines.flatMap((one) => [`    ${quoted(one.name)}: [`, ...over(one.rows).map((row) => `      [${own.map((column) => literal((row as Row)[column] ?? null)).join(', ')}],`), '    ],']),
      '  }',
      `  return all[name]!.map((one) => (${object(Object.fromEntries(own.map((column, at) => [column, `one[${at}]`])))}))`,
      '}',
    ]),
    ...(isPlaced && steps.length > MANY ? ['', `function steps() {\n  return ${indented(filled(steps.map((one) => quoted(String(one)))))}\n}`] : []),
  ] // prettier-ignore
}

/** The letters of the page, which a file has in it, so that it looks the same where nobody has them. */
async function letters(): Promise<string> {
  const reader = new FileReader()
  const read = new Promise((done) => reader.addEventListener('load', done))
  reader.readAsDataURL(new Blob([await (await fetch(font)).arrayBuffer()], { type: 'font/woff2' }))
  await read
  return reader.result as string
}

/** What one kind of chart has in its file: what somebody would change first, the function that gives TanStack Charts one chart, and the numbers. */
export interface Part {
  settings: string[]
  charted: string[]
  appended: string[]
  imports?: string[]
  /** The name of the colour that is around the letters, where they stand on something. */
  halo?: string
}

/** The chart of a tile as a file, which `uvx deno run` draws. */
export async function figureOf(asked: Asked): Promise<string> {
  const plan = planned(asked)
  const { mark } = plan.tile
  const part: Part =
    mark === 'map' ? (await import('./mapCode')).mapCode(plan, asked)
    : mark === 'sankey' ? (await import('./sankeyCode')).sankeyCode(plan, asked)
    : { settings: settings(plan), charted: charted(plan), appended: appended(plan) } // prettier-ignore
  const body = ['const rows = numbers()', '', ...part.charted, '', ...sheet(plan, part.halo), '', ...part.appended].join('\n')
  const top = part.settings.join('\n')
  /** A word that a title may have too is needed where it is called. */
  const needs = ([name]: [string, string]) => new RegExp(['brief', 'feature', 'link', 'mesh', 'rect', 'text'].includes(name) ? `\\b${name}\\(` : `\\b${name}\\b`).test(top + body)
  const named = IMPORTS.filter(needs)
  const from = [...new Set(named.map(([, where]) => where))].map((where) => `import { ${named.flatMap(([name, one]) => (one === where ? [name] : [])).join(', ')} } from '${where}'`)
  const comment = [asked.tile.title || 'A chart', '', 'The chart as specsolve-workbench draws it, with TanStack Charts. In the folder of this file,', '', `    uvx deno run --allow-write=. ${asked.file}`, '', `draws it as ${asked.file.replace(/ts$/, 'svg')}.`, '', ...asked.about]
  return [
    '/**',
    ...comment.map((one) => ` * ${one.replaceAll('*/', '* /')}`.trimEnd()),
    ' */',
    ...from,
    ...(part.imports ?? []),
    '',
    top,
    '',
    ...HELPERS.filter(needs).flatMap(([, code]) => [code, '']),
    body,
    '',
    "/** The font 'Instrument Sans', under the SIL Open Font License. */",
    `function font() {\n  return '${await letters()}'\n}`,
    '',
  ].join('\n')
}
