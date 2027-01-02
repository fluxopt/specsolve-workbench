/** A tile drawn: the one place that decides what a bar, a line, an area or a cell looks like. `map.tsx` has what stands on a map, and `sankey.tsx` the ribbons of a Sankey. */
import {
  areaY,
  barX,
  barY,
  cell,
  defineChart,
  dot,
  group,
  lineY,
  ruleX,
  ruleY,
  text,
  type ChartCurve,
  type ChartFocusStrategy,
  type ChartPoint,
  type ChartValue,
  type ConfiguredColorScaleLike,
} from '@tanstack/charts'
import { crosshair } from '@tanstack/charts/crosshair'
import { decorative } from '@tanstack/charts/mark/decorative'
import { Chart } from '@tanstack/charts/react'
import { scaleBand } from '@tanstack/charts/scales/band'
import { scaleLinear } from '@tanstack/charts/scales/linear'
import { scaleOrdinal } from '@tanstack/charts/scales/ordinal'
import { scalePoint } from '@tanstack/charts/scales/point'
import { scaleUtc } from '@tanstack/charts/scales/time'
import { tooltip } from '@tanstack/charts/tooltip'
import { createContext, lazy, Suspense, use, useId, useMemo, useRef, useState, type PointerEvent } from 'react'

import type { Cell, DrawnRows, Labels, Project, Row, Table, Tile } from './api'
import { paint } from './colours'
import { flowing, thick, type Flow } from './flows'
import { label, plural, quantity, tick } from './format'
import { isIn, linesOver, withSteps, type Line } from './lines'
import { useSize } from './parts'
import { dashOf, patternsFor, patternsOf, Swatch, textureOf, Textures } from './patterns'
import { Recolor } from './Recolor'
import { moment, stepOf } from './steps'
import { nameOf } from './view'

const Places = lazy(() => import('./map'))
const Sankey = lazy(() => import('./sankey'))

/** The compared dimension of the project and what `colors.yaml` has, for every chart. */
export const ProjectContext = createContext<Pick<Project, 'compared' | 'colored'>>({ compared: 'run', colored: {} })

/** A colour between three, *t* from 0 to 1. The stylesheet picks them for light and dark. */
const between = (t: number, low: string, high: string, top: string) =>
  t < 0.5 ? `color-mix(in oklab, var(${high}) ${t * 200}%, var(${low}))` : `color-mix(in oklab, var(${top}) ${t * 200 - 100}%, var(${high}))`

/** The shade of *amount*: on a ramp of one hue from the lowest of its tile to the highest, or out from zero in one of two. */
export function shade(frame: Pick<Frame, 'low' | 'high' | 'around'>, amount: number): string {
  if (!frame.around) return between(share(frame, amount), '--ramp-low', '--ramp-high', '--ramp-top')
  const far = Math.min(shareOf(frame, amount), 1)
  return amount < 0 ? between(far, '--ramp-zero', '--below-high', '--below-top') : between(far, '--ramp-zero', '--ramp-high', '--ramp-top')
}

const distinct = (rows: Row[], column: string | null) => [...new Set(column === null ? [] : rows.map((row) => row[column] ?? null))]
const time = (value: Cell | undefined) => new Date(moment(value))

/** Every *n*th label, so that at most *most* are left to print. */
const thinned = <T,>(labels: T[], most: number) => labels.filter((_, at) => at % Math.ceil(labels.length / most) === 0)

const months = new Intl.DateTimeFormat('en', { month: 'short', timeZone: 'UTC' })

/** Where the months of a long row of *steps* start, or its years, by the name of each, January being its year. A week is of the month that has most of it, but for the last, whose days the data may not have. */
function calendar(steps: Cell[], every: string | number | undefined): Map<string, string> {
  const day = (one: Cell) => new Date(moment(one) + (every === 'week' && one !== steps.at(-1) ? 3 * 86_400_000 : 0)).toISOString()
  const starts = (length: number) => steps.filter((one, at) => at === 0 || day(one).slice(0, length) !== day(steps[at - 1]!).slice(0, length))
  const [month, year] = [starts(7), starts(4)]
  const name = (one: Cell) => (day(one).slice(5, 7) === '01' || month.length > 24 ? day(one).slice(0, 4) : months.format(new Date(day(one))))
  return new Map(thinned(month.length > 24 ? year : month, 4).map((one) => [String(one), name(one)]))
}

/** Beside the largest number of a chart, one this small is what a solver leaves instead of a zero, and moves no axis. */
export const NOISE = 1e-6

/** How many names fit along bars or down cells. Of more, the largest are drawn, and the table has the rest. */
const NAMES = 40

/** What every panel of one tile shares, so that a height or a shade means the same in each. */
export interface Frame {
  tile: Tile
  columns: Table['columns']
  /** The column drawn as length, height or colour. */
  value: string
  /** The column it is drawn along. */
  along: string
  sideways: boolean
  /** The labels along the axis, in order. */
  steps: Cell[]
  /** How many names there are, where only the largest of them are drawn. */
  of: number | null
  /** The labels down the side of cells, in order. */
  down: Cell[]
  low: number
  high: number
  /** Whether shades go out from zero, as they do for what is below zero as well, and for a change. */
  around: boolean
  /** How many numbers, or how many bars of several, the axis of the tile leaves out in part. */
  beyond: number
  /** The lines over the chart, those of all panels. */
  lines: Line[]
  /** The labels of the colour that the rows have, in order. */
  kinds: Cell[]
  /** The colour of one of them, by its place among all there are. */
  colour: (kind: string) => string
  /** The pattern of each label that has one, in order, and the id of the textures. */
  patterns: Map<string, number>
  id: string
  /** What `seriesOf` the rows comes to, in order. */
  series: string[]
  /** What the length of a duration curve is in, or the dimensions whose labels it counts. */
  durationUnit: string
  /** Whether the numbers of a map are prices or shares, which have a shade and no size. */
  isRate: boolean
  /** The radius of the largest circle on a map, in pixels, which leaves the others some room, whichever of them a filter keeps. */
  widest: number
}

/** *tile* with every channel named: the value of an entry is the height of its chart, or the colour of its cells. */
const drawn = (tile: Tile): Tile =>
  tile.show === null ? tile
  : tile.mark === 'cells' ? { ...tile, color: 'value' }
  : { ...tile, y: 'value', x: tile.duration ? 'duration' : tile.x } // prettier-ignore

/** A line that goes up or down at one place, and is level up to the next: a number holds for as long as it lasts. */
const LEVEL: ChartCurve = { line: (points) => points.map(([x, y], at) => (at === 0 ? `M${x},${y}` : `V${y}H${x}`)).join(''), area: () => '' }

/** A line over bars that each have a name: nothing runs from one name to the next, so each has a piece of it, as wide as it is and no wider than *most*. */
const pieces = (most: number): ChartCurve => ({
  line: (points) => {
    const apart = points.slice(1).map(([x], at) => x - points[at]![0])
    const half = Math.min(most, 0.8 * Math.min(...apart, 60)) / 2
    return points.map(([x, y]) => `M${x - half},${y}H${x + half}`).join('')
  },
  area: () => '',
})

/**
 * Of each curve the number that holds at the pointer: that of the first point which is no shorter. The shortest is first,
 * because the chart says the same until the first of them is another, and that is the one that the pointer passes next.
 */
const holding: ChartFocusStrategy<Row, number, number> = {
  resolve: (points, { x }) => {
    const last = points.reduce((most, point) => Math.max(most, point.x), 0)
    return heldAt(points, Math.min(x, last)).toSorted((a, b) => a.x - b.x)
  },
  group: (points, { point }) => [point, ...heldAt(points, point.x).filter((one) => one.group !== point.group)],
  navigation: (points) => points.filter((point) => point.xValue > 0).toSorted((a, b) => a.x - b.x),
}
function heldAt(points: readonly ChartPoint<Row, number, number>[], x: number) {
  const held = new Map<Point['group'], ChartPoint<Row, number, number>>()
  for (const point of points) if (point.xValue > 0 && point.x >= x && point.x < (held.get(point.group)?.x ?? Infinity)) held.set(point.group, point)
  return [...held.values()]
}

const isBar = (tile: Tile) => tile.mark === 'bar' || tile.mark === 'grouped'

/** The column a chart draws as length, height or colour: a bar lies on its side where `y` is no number. */
const measure = (tile: Tile, columns: Table['columns']) =>
  tile.mark === 'cells' ? tile.color! : isBar(tile) && columns[tile.y!] !== 'number' ? tile.x! : tile.y!

/** The names in *columns*, the one that comes to the most first. */
function largest(rows: Row[], columns: string[], value: string): Cell[] {
  const sizes = new Map<Cell, number>()
  for (const column of columns) for (const row of rows) sizes.set(row[column] ?? null, (sizes.get(row[column] ?? null) ?? 0) + Math.abs(row[value] as number))
  return [...sizes].sort(([, a], [, b]) => b - a).map(([name]) => name)
}

/** Where the numbers start and end: as the tile says, and where it leaves an end open, as the rows have it, if that is on the right side of the other. */
function axis(tile: Tile, low: number, high: number): [number, number] {
  const [from, to] = tile.axis ?? [null, null]
  return [from ?? (to === null || low < to ? low : to - Math.abs(to || 1)), to ?? (from === null || high > from ? high : from + Math.abs(from || 1))]
}

/** What tells one line, area or bar from the others at the same place: its colour and its pattern. */
const seriesOf = ({ color, pattern }: Tile, value: string, row: Row) => [color === null ? value : row[color], ...(pattern === null ? [] : [row[pattern]])].map(String).join('|')

function framed(tile: Tile, { columns, duration_unit, is_rate: isRate = false, drawn_lines, colors }: Charted['table'], every: Row[], labels: Labels, compared: string, id: string): { frame: Frame; rows: Row[] } {
  const sideways = isBar(tile) && columns[tile.y!] !== 'number'
  const value = measure(tile, columns)
  const along = sideways ? tile.y! : tile.x!
  const names = tile.mark === 'cells' ? tile.y! : along
  const ends = tile.mark === 'sankey' ? [along, tile.to!] : [names]
  const sized = isBar(tile) || tile.mark === 'cells' || tile.mark === 'sankey' ? largest(every, ends, value) : []
  const crowded = columns[names] === 'text' && sized.length > NAMES
  const listed = crowded || tile.order === 'size' ? sized.slice(0, crowded ? NAMES : undefined) : null
  const rows = crowded ? every.filter((row) => ends.every((end) => listed!.includes(row[end] ?? null))) : every
  const totals = new Map<string, number>()
  for (const row of rows) {
    const amount = row[value] as number
    const stacked = tile.mark === 'bar' || tile.mark === 'area' || (tile.mark === 'map' && !isRate && tile.to === null)
    const bar = stacked ? `${row[along]}|${tile.facet && row[tile.facet]}|${amount < 0}` : String(totals.size)
    totals.set(bar, (totals.get(bar) ?? 0) + amount)
  }
  const steps = listed && names === along ? listed : sideways && along !== compared ? distinct(rows, along) : ordered(withSteps(along, rows, drawn_lines), along, labels)
  const lines = linesOver(along, steps, drawn_lines)
  const amounts = [...totals.values(), ...lines.flatMap((line) => line.rows.map((row) => row.value as number))]
  const from = isRate && !tile.against ? amounts : [0, ...amounts]
  const [least, most] = [from.reduce((a, b) => Math.min(a, b), Infinity), from.reduce((a, b) => Math.max(a, b), -Infinity)]
  const noise = Math.max(most, -least) * NOISE
  const [low, high] = axis(tile, Math.abs(least) < noise ? 0 : least, Math.abs(most) < noise ? 0 : most)
  const coloured = tile.color !== null && tile.mark !== 'cells'
  const colours = new Map(colors.map(([one, hue]) => [String(one), paint(hue)]))
  const kinds = coloured ? ordered(rows, tile.color!, labels) : []
  const patterned = tile.pattern === null ? [] : ordered(rows, tile.pattern, labels)
  const patterns = patternsOf(patterned, labels[tile.pattern ?? ''] ?? patterned, patternsFor(tile.mark === 'line'))
  const place = (row: Row) => (coloured ? kinds.indexOf(row[tile.color!] ?? null) : 0) * patterns.size + [...patterns.keys()].indexOf(String(row[tile.pattern ?? '']))
  const series = new Map(rows.map((row) => [seriesOf(tile, value, row), row]))
  const frame = {
    tile,
    columns,
    value,
    along,
    sideways,
    steps,
    of: crowded ? sized.length : null,
    down: tile.mark !== 'cells' ? [] : (listed ?? ordered(rows, tile.y!, labels)),
    low,
    high,
    around: tile.against !== null || low < 0,
    beyond: amounts.filter((amount) => amount < low - noise || amount > high + noise).length,
    lines,
    kinds,
    colour: (kind: string) => (coloured ? colours.get(kind) ?? paint(null) : paint('blue')),
    patterns,
    id,
    series: tile.pattern === null ? kinds.map(String) : [...series].sort(([, a], [, b]) => place(a) - place(b)).map(([one]) => one),
    durationUnit: duration_unit || (tile.duration ?? []).join(' × '),
    isRate,
    widest: Math.min(26, Math.max(8, 78 / Math.sqrt((labels[along] ?? distinct(rows, along)).length))),
  }
  return { frame, rows }
}

/** The labels of *column* that *rows* have, in the order the server gave, which it gives for all but a number or a time. */
function ordered(rows: Row[], column: string, labels: Labels): Cell[] {
  const present = distinct(rows, column)
  const inOrder = (a: Cell, b: Cell) => (typeof a === 'number' && typeof b === 'number' ? a - b : String(a) < String(b) ? -1 : 1)
  return labels[column]?.filter((one) => present.includes(one)) ?? present.sort(inOrder)
}

type Point = ChartPoint<Row, ChartValue, ChartValue>

function define(frame: Frame, rows: Row[], panel: Cell, plot: Plot) {
  const { tile, columns, value, along, sideways, steps, down, kinds, low, high } = frame
  const amount = (row: Row) => row[value] as number
  const step = (row: Row) => String(row[along])
  const name = tile.show === null ? value : nameOf(tile.show)
  const isBalance = tile.show?.startsWith('terms.')
  const hue = (row: Row) => (tile.color === null ? value : String(row[tile.color]))
  const series = (row: Row) => seriesOf(tile, value, row)
  const patternOf = (row: Row) => frame.patterns.get(String(row[tile.pattern ?? ''])) ?? 0
  /** *some* of the rows with how the lines of them are dashed, which a mark has one way alone. */
  const dashed = (some: Row[]) => [...new Set(tile.pattern === null ? [0] : frame.patterns.values())].map((pattern) => ({ dash: dashOf(pattern), rows: some.filter((row) => patternOf(row) === pattern) }))
  /** The same shapes once more with their texture alone, which lies over the colour. */
  const textured = tile.pattern !== null && tile.mark !== 'line'
  const texture = (row: Row) => textureOf(frame.id, patternOf(row))
  const key = (row: Row) => `${step(row)}|${tile.mark === 'cells' ? row[tile.y!] : series(row)}`
  const names = kinds.map(String)
  const signed = (some: number) => `${tile.against && some > 0 ? '+' : ''}${quantity(some + 0)} ${tile.unit}`.trimEnd()
  const stacked = tile.mark === 'bar' || tile.mark === 'area'
  const side = tile.mark === 'grouped' ? { layout: group({ scale: scaleBand<string>().domain(frame.series).padding(0.06) }) } : {}
  const round = (stack: boolean) => ({ end: 4, ...(stack && { stack: 'outer' as const }) })

  const [areas, halves] = tile.mark === 'area' ? halved(rows, value, series) : [[], new Map<Row, Row>()]

  const lines = frame.lines.map((line) => ({ ...line, rows: line.rows.filter((row) => isIn(row, tile.facet, panel)) }))
  const lineOf = new Map(lines.flatMap(({ name, rows }) => rows.map((row) => [row, name] as const)))
  /** Each line, with an edge that keeps it apart from the areas and bars it runs over. */
  const over = <X extends string | number | Date>(position: (row: Row) => X) =>
    lines.flatMap(({ name, rows, dash }) => {
      const named = isBar(tile) && columns[along] === 'text'
      const drawn = { x: position, y: amount, z: () => name, key: step, ...(named && { curve: pieces(tile.mark === 'bar' ? 44 : Infinity) }) }
      return [
        decorative(lineY(tile.mark === 'line' ? [] : rows, { ...drawn, stroke: 'var(--bg)', strokeWidth: 5 })),
        lineY(rows, { ...drawn, stroke: 'var(--ink)', strokeWidth: 2, strokeDasharray: dash }),
        dot(steps.length === 1 && !named ? rows : [], { ...drawn, fill: 'var(--ink)', r: 4, ...gap }),
      ]
    })

  const titled = (shown: Row[]) => {
    if (tile.duration) return `for ${tick(Math.min(...shown.map((row) => row.duration as number)))} ${frame.durationUnit}, at least`
    return tile.mark === 'cells' ? `${heading(tile.x!, shown[0]!, tile)}, ${heading(tile.y!, shown[0]!, tile)}` : heading(along, shown[0]!, tile)
  }
  const told = (row: Row) => [...new Set([tile.color, tile.pattern])].flatMap((column) => (column === null ? [] : label(row[column], stepOf(tile, column)))).join(', ') || name
  const content = (points: readonly Point[]) => {
    const all = [...new Set(points.map((point) => halves.get(point.datum) ?? point.datum))]
    const [shown, over] = [all.filter((row) => !lineOf.has(row)), all.filter((row) => lineOf.has(row))]
    const together = stacked && !isBalance && shown.length > 1 ? [{ label: 'together', value: signed(shown.reduce((sum, row) => sum + amount(row), 0)) }] : []
    return {
      title: titled(all),
      rows: [
        ...shown.map((datum) => ({
          label: tile.mark === 'cells' ? name : told(datum),
          value: signed(amount(datum)),
          color: tile.mark === 'cells' ? shade(frame, amount(datum)) : frame.colour(hue(datum)),
        })),
        ...together,
        ...over.map((row) => ({ label: lineOf.get(row)!, value: signed(amount(row)), color: 'var(--ink)' })),
      ],
    }
  }
  const common = {
    color: {
      scale: scaleOrdinal<string, string>()
        .domain(tile.color === null ? [value] : names)
        .range(tile.color === null ? [paint('blue')] : names.map(frame.colour)),
    },
    tooltip: { use: tooltip, content },
    svgAnimation: { duration: 250, easing: 'ease-in-out' as const },
    clip: frame.beyond > 0,
  }
  const band = (labels: Cell[], most: number, column = along) => {
    const every = stepOf(tile, column)
    const starts = columns[column] === 'time' && labels.length > 40 ? calendar(labels, every) : null
    return {
      scale: scaleBand<string>()
        .domain(labels.map(String))
        .padding(tile.mark === 'cells' ? 0 : 0.25),
      axis: { ticks: { values: starts ? [...starts.keys()] : thinned(labels.map(String), every === '.hour' ? 8 : most), format: (one: string) => starts?.get(one) ?? label(one, every) } },
    }
  }
  const baseline = { stroke: 'var(--field)' }
  const gap = { stroke: 'var(--bg)', strokeWidth: 2 }
  const axis = { label: [...(tile.against ? ['change'] : []), tile.unit || (tile.show === null ? value : '')].filter(Boolean).join(', ') || undefined, ticks: { format: tick } }

  /** The axis of the number, out to a round one but for an end that the tile sets. */
  const amounts = (from: number, to: number) => {
    const [first, last] = scaleLinear().domain([from, to]).nice(5).domain() as [number, number]
    const scale = scaleLinear().domain(tile.axis ? [tile.axis[0] ?? first, tile.axis[1] ?? last] : [from, to])
    return { scale, nice: tile.axis === null, grid: true, axis }
  }

  if (tile.mark === 'cells')
    return defineChart({
      marks: [cell(rows, { x: step, y: (row) => String(row[tile.y!]), color: amount, key, inset: steps.length > 40 || stepOf(tile, tile.y!) === '.hour' ? 0 : 1 })],
      scales: { x: band(steps, 12), y: band(down, 40, tile.y!) },
      ...common,
      color: { scale: shades(frame) },
    })

  if (sideways) {
    const single = tile.color === null && tile.pattern === null
    const apart = tile.mark === 'grouped'
    const room = (end: number, set: number | null | undefined) => end * (single && (set ?? null) === null ? 1.18 : 1)
    const shape = { x: amount, y: step, color: hue, z: series, key, maxThickness: 24, radius: round(!apart), ...side }
    const bars = [barX(rows, { ...shape, ...gap }), ...(textured ? [decorative(barX(rows, { ...shape, fill: texture }))] : [])]
    const tips = ([[1, 'start'], [-1, 'end']] as const).map(([sign, anchor]) => {
      const some = single ? rows.filter((row) => amount(row) < 0 === sign < 0) : []
      return decorative(text(some, { x: amount, y: step, text: (row) => quantity(amount(row)), anchor, dx: 6 * sign, fill: 'var(--ink)', fontSize: 12 }))
    })
    return defineChart({
      marks: [...bars, ...tips, ruleX([0], baseline)],
      scales: { x: amounts(room(low, tile.axis?.[0]), room(high, tile.axis?.[1])), y: band(steps, 40) },
      focus: 'group-y',
      ...common,
    })
  }

  const y = amounts(low, high)
  if (isBar(tile)) {
    const shape = { x: step, y: amount, color: hue, z: series, key, maxThickness: 40, radius: round(tile.mark === 'bar'), ...side }
    return defineChart({
      marks: [barY(rows, { ...shape, ...gap }), ...(textured ? [decorative(barY(rows, { ...shape, fill: texture }))] : []), ...over(step), ruleY([0], baseline)],
      scales: { x: band(steps, 12), y },
      focus: 'group-x',
      ...common,
    })
  }

  /** A plot that cuts what is beyond it would cut the dots at its sides in half. */
  const dotted = tile.mark === 'line' && (steps.length === 1 || (steps.length <= 12 && frame.beyond === 0))
  const drawing = <X extends string | number | Date>(position: (row: Row) => X) => {
    const shape = { x: position, y: amount, color: hue, z: (row: Row) => `${series(row)}|${halves.has(row) && row[HALF]}`, key: (row: Row) => `${key(row)}|${row[HALF] ?? ''}` }
    return [
      areaY(areas, { ...shape, fillOpacity: 0.9, stroke: 'var(--bg)', strokeWidth: steps.length > 100 ? 0.5 : 1.5 }),
      ...(textured ? [decorative(areaY(areas, { ...shape, fill: texture, fillOpacity: 1 }))] : []),
      ...dashed(tile.mark === 'line' ? rows : []).map(({ dash, rows }) => lineY(rows, { x: position, y: amount, color: hue, z: series, key, strokeWidth: 2, ...dashing(dash) })),
      dot(dotted ? rows : [], { x: position, y: amount, color: hue, z: series, key, r: 4, ...gap }),
      ...over(position),
    ]
  }
  const probe = { id: 'plot', resolve: ({ chart }: { chart: Plot }) => ((plot.x = chart.x), (plot.width = chart.width), {}) }
  const rest = { focus: 'group-x', maxFocusDistance: Number.POSITIVE_INFINITY, controls: [probe], ...common } as const
  const guides = [ruleY([0], baseline), crosshair({ x: { label: false }, y: false })]
  if (tile.duration) {
    const starts = rows.filter((row, at) => at === 0 || series(row) !== series(rows[at - 1]!)).map((row) => ({ ...row, duration: 0 }))
    const curves = dashed([...starts, ...rows]).map(({ dash, rows }) => lineY(rows, { x: (row) => row.duration as number, y: amount, color: hue, z: series, key, strokeWidth: 2, curve: LEVEL, ...dashing(dash) }))
    const x = { scale: scaleLinear, axis: { label: frame.durationUnit, ticks: { spacing: 70, format: tick } } }
    return defineChart({ marks: [...curves, ...guides], scales: { x, y }, ...rest, focus: holding })
  }
  if (columns[along] === 'time')
    return defineChart({ marks: [...drawing((row) => time(row[along])), ...guides], scales: { x: { scale: scaleUtc, axis: { ticks: { spacing: 60 } } }, y }, ...rest })
  if (columns[along] === 'number') {
    const x = { scale: scaleLinear, axis: { ticks: { values: thinned(steps as number[], 8), format: (one: number) => label(one, stepOf(tile, along)) } } }
    return defineChart({ marks: [...drawing((row) => row[along] as number), ...guides], scales: { x, y }, ...rest })
  }
  return defineChart({ marks: [...drawing(step), ...guides], scales: { x: { scale: scalePoint<string>().domain(steps.map(String)) }, y }, ...rest })
}

/** A line with a *dash*, whose pieces are as long as it says. A whole line has round ends. */
const dashing = (dash: string | undefined) => (dash ? { strokeDasharray: dash, lineCap: 'butt' as const } : {})

/** The column that says which half of a series a row of `halved` is of. No spec can have a dimension of that name. */
const HALF = 'its half'

/**
 * *rows* for a stack of areas, where a series that is above zero at one step and below it at another is two: what is
 * above, and what is below. One area over both would run across all that is stacked between them. With them is the row
 * that each half is of.
 */
function halved(rows: Row[], value: string, series: (row: Row) => string): [Row[], Map<Row, Row>] {
  const amount = (row: Row) => row[value] as number
  const [above, below] = [1, -1].map((sign) => new Set(rows.filter((row) => amount(row) * sign > 0).map(series))) as [Set<string>, Set<string>]
  const halves = new Map<Row, Row>()
  const areas = rows.flatMap((row) => {
    if (!above.has(series(row)) || !below.has(series(row))) return [row]
    return [Math.max, Math.min].map((half, at) => {
      const one = { ...row, [value]: half(amount(row), 0), [HALF]: at }
      halves.set(one, row)
      return one
    })
  })
  return [areas, halves]
}

/** Where *amount* stands between the lowest and the highest of its tile, from 0 to 1. */
const share = ({ low, high }: Pick<Frame, 'low' | 'high'>, amount: number) => (high === low ? 0 : Math.min(Math.max((amount - low) / (high - low), 0), 1))

/** How large *amount* is beside the largest of its tile, from 0 to 1: the area of its circle on a map. */
export const sizeOf = ({ low, high }: Pick<Frame, 'low' | 'high'>) => Math.max(high, -low)
export const shareOf = (frame: Pick<Frame, 'low' | 'high'>, amount: number) => Math.abs(amount) / (sizeOf(frame) || 1)

/** The ramp as a colour scale, which the library takes as one because it can be copied. */
const shades = (frame: Frame): ConfiguredColorScaleLike<number, string> =>
  Object.assign((amount: number) => shade(frame, amount), {
    copy: () => shades(frame),
    domain: () => [frame.low, frame.high],
    range: () => [shade(frame, frame.low), shade(frame, frame.high)],
  })

/** A label with the name of its column where the label is a bare number, as `year 2045`, `winter` and `14:00`. */
export const heading = (column: string, row: Row, tile?: Tile) => {
  const step = tile && stepOf(tile, column)
  return (typeof row[column] === 'number' && step !== '.hour' ? `${column} ` : '') + label(row[column], step)
}

/** How high a row of cells is, and how low it may be: an hour of the day needs no name of its own to be read. */
const rowOf = (tile: Tile) => (stepOf(tile, tile.y!) === '.hour' ? [12, 6] : [34, 20]) as [number, number]

/** Where a chart has its plot, which it says as it is drawn. */
interface Plot {
  x: number
  width: number
}

interface Charted {
  tile: Tile
  table: Table & Pick<DrawnRows, 'duration_unit' | 'is_rate' | 'places' | 'colors' | 'colored_by' | 'drawn_lines'>
  labels: Labels
  height?: number
  /** Whether it takes the height that its box has, and how low the box may be: as it *wants* to be, or the *least* that can be read. */
  fills?: 'wanted' | 'least'
  /** What a click on a label of the legend does; a legend that nothing follows from is text. */
  pick?: (label: string) => void
  /** What a drag over a scale does, given the first and the last step under it. */
  zoom?: (first: Cell, last: Cell) => void
}

/** A tile's rows as its chart: one panel, or one per label of `facet`, every panel on the same scale. */
export function TileChart({ tile: asked, table, labels, height: tall, fills, pick, zoom }: Charted) {
  const { compared } = use(ProjectContext)
  const id = useId()
  const drawing = useMemo(() => {
    const tile = drawn(asked)
    const finite = table.rows.filter((row) => typeof row[measure(tile, table.columns)] === 'number')
    const { frame, rows } = framed(tile, table, finite, labels, compared, id)
    const sorted = sort(rows, frame)
    const panels = tile.facet === null ? [null] : ordered(rows, tile.facet, labels)
    return {
      frame,
      left: table.rows.length - finite.length,
      map: tile.mark === 'map' ? placed(frame, rows, table.places ?? {}, labels) : null,
      sankey: tile.mark === 'sankey' ? ribboned(frame, rows, panels, labels, table.colors) : null,
      panels: panels.map((panel) => {
        const plot: Plot = { x: 0, width: 0 }
        const some = tile.facet === null ? sorted : sorted.filter((row) => row[tile.facet!] === panel)
        return { panel, plot, some, definition: tile.mark === 'map' || tile.mark === 'sankey' ? null : define(frame, some, panel, plot) }
      }),
    }
  }, [asked, table, labels, compared, id])
  const { frame, map, sankey, panels, left } = drawing
  const { tile } = frame
  const below = (map ?? sankey)?.below ?? 0
  if (table.rows.length === 0) return <p className="note">There is no row for this selection.</p>
  if (left === table.rows.length) return <p className="note">None of the {left} rows has a finite number to draw. The table has them.</p>
  if (map?.none) return <p className="note">No {map.none.column} of this selection has a place in {map.none.file}. The table has the numbers.</p>
  if (sankey?.panels.every((flows) => flows.length === 0)) return <p className="note">Nothing of this selection is above zero, so nothing runs. The table has the numbers.</p>
  const titled = (panel: Cell) => (panel === null ? tile.title : `${tile.title}, ${label(panel, stepOf(tile, tile.facet!))}`)
  return (
    <>
      {tile.mark === 'cells' || frame.isRate ? <Ramp frame={frame} /> : tile.color !== null || frame.lines.length > 0 ? <Legend frame={frame} table={table} pick={pick} /> : null}
      {map && !frame.isRate && <Sizes frame={frame} />}
      {sankey && tile.unit && <p className="scale">in {tile.unit}</p>}
      {tile.pattern !== null && <Textures id={id} />}
      {tile.pattern !== null && tile.pattern !== tile.color && <Patterns frame={frame} />}
      <Panels frame={frame} count={panels.length} tall={tall} fills={fills}>
        {(height) =>
          panels.map(({ panel, plot, some, definition }, at) => (
            <figure key={String(panel)} className={['cells', 'map', 'sankey'].includes(tile.mark) ? tile.mark : undefined}>
              {panel !== null && <figcaption>{heading(tile.facet!, { [tile.facet!]: panel }, tile)}</figcaption>}
              {definition ? (
                <Zoom frame={frame} plot={plot} zoom={zoom}>
                  <Chart definition={definition} height={height} ariaLabel={titled(panel)} />
                </Zoom>
              ) : sankey?.panels[at]!.length === 0 ? (
                <p className="note">Nothing is above zero here.</p>
              ) : (
                <Suspense fallback={<div style={{ height }} />}>
                  {sankey ? (
                    <Sankey tile={tile} flows={sankey.panels[at]!} all={sankey.panels} colour={sankey.colour} height={height} title={titled(panel)} />
                  ) : (
                    <Places frame={frame} rows={some} places={table.places!} stops={map!.stops} around={map!.around} height={height} title={titled(panel)} />
                  )}
                </Suspense>
              )}
            </figure>
          ))
        }
      </Panels>
      {frame.of !== null && <p className="note">The {NAMES} largest of {frame.of} are drawn. The table has them all.</p>}
      {frame.beyond > 0 && (
        <p className="note warning">
          {plural(frame.beyond, 'number')} {frame.beyond === 1 ? 'is' : 'are'} beyond the {tile.mark === 'cells' ? 'colours' : 'axis'}. The table has all of them.
        </p>
      )}
      {map?.nowhere.map(({ file, names }) => (
        <p key={file} className="note warning">
          {listing(names)} {names.length === 1 ? 'has' : 'have'} no place in {file}, and {names.length === 1 ? 'is' : 'are'} in the table alone.
        </p>
      ))}
      {below > 0 && (
        <p className="note warning">
          {plural(below, 'number')} {below === 1 ? 'is' : 'are'} below zero, which no {sankey ? 'ribbon' : 'part of a pie'} can be. The table has {below === 1 ? 'it' : 'them'}.
        </p>
      )}
      {left > 0 && <p className="note">{left} rows have no finite number, and are in the table alone.</p>}
    </>
  )
}

/** Where a map looks, and what of *rows* it cannot draw: labels without a place, and in a pie a number below zero. */
function placed({ tile, value }: Frame, rows: Row[], places: NonNullable<DrawnRows['places']>, labels: Labels) {
  const columns = [...new Set([tile.x!, tile.to ?? tile.x!])].map((column) => {
    const [{ file, at }, present] = [places[column]!, distinct(rows, column)]
    const names = present.filter((one) => !(String(one) in at)).map((one) => label(one))
    const stops = (labels[column] ?? present).flatMap((one) => (at[String(one)] ? [{ name: label(one, stepOf(tile, column)), at: at[String(one)]! }] : []))
    return { column, file, names, stops, none: names.length === present.length }
  })
  const files = new Set(columns.map(({ file }) => file))
  const stops = new Map(columns.flatMap((one) => one.stops).map((one) => [`${one.name}|${one.at.join()}`, one]))
  return {
    stops: [...stops.values()],
    around: [...stops.values()].map(({ at }) => at),
    nowhere: [...files].map((file) => ({ file, names: [...new Set(columns.flatMap((one) => (one.file === file ? one.names : [])))] })).filter(({ names }) => names.length > 0),
    none: columns.find(({ none }) => none),
    below: tile.color === null ? 0 : rows.filter((row) => (row[value] as number) < 0).length,
  }
}

/** What runs in each of *panels*, and the colour of each name that something comes from. */
function ribboned(frame: Frame, rows: Row[], panels: Cell[], labels: Labels, colors: DrawnRows['colors']) {
  const { tile } = frame
  const found = panels.map((panel) => flowing(frame, tile.facet === null ? rows : rows.filter((row) => row[tile.facet!] === panel), labels))
  const colours = new Map(colors.map(([one, hue]) => [label(one, stepOf(tile, tile.x!)), paint(hue)]))
  return {
    panels: found.map(({ flows }): Flow[] => flows),
    below: found.reduce((sum, one) => sum + one.below, 0),
    colour: (name: string) => colours.get(name) ?? paint(null),
  }
}

/** *names* in a sentence, the first few by name. */
export const listing = (names: string[]) => (names.length > 5 ? `${names.slice(0, 4).join(', ')} and ${names.length - 4} others` : names.join(', ').replace(/, ([^,]*)$/, ' and $1'))

/** The least width of a panel, the height of its name and the gap under it, in pixels. The stylesheet has the last two too. */
const [SLIM, NAME, BELOW] = [190, 22, 10]

interface Paneled {
  frame: Frame
  count: number
  tall?: number
  fills?: 'wanted' | 'least'
  /** The panels, each with a chart so many pixels high. */
  children: (height: number) => React.ReactNode
}
/** Up to three panels beside each other, as many as there is room for. */
function Panels({ frame, count, tall, fills, children }: Paneled) {
  const [box, size] = useSize<HTMLDivElement>()
  const across = size ? Math.max(1, Math.min(count, 3, Math.floor(size[0] / SLIM))) : 1
  const down = Math.ceil(count / across)
  const name = frame.tile.facet === null ? 0 : NAME
  const wanted = fills === 'least' ? leastOf(frame) : heightOf(frame, count, tall)
  const all = down * (wanted + name + BELOW) - BELOW
  const height = fills && size ? Math.floor((Math.max(size[1], all) + BELOW) / down) - BELOW - name : wanted
  return (
    <div ref={box} className={fills ? 'panels fills' : 'panels'} style={{ '--n': across, minHeight: fills && all } as React.CSSProperties}>
      {size && children(height)}
    </div>
  )
}

/** A chart over a scale, of which a drag takes a stretch. Touch has the dates under the chart for that. */
function Zoom({ frame: { steps, columns, along, tile }, plot, zoom, children }: { frame: Frame; plot: Plot; zoom?: Charted['zoom']; children: React.ReactNode }) {
  const [drag, setDrag] = useState<[number, number] | null>(null)
  const box = useRef<HTMLDivElement>(null)
  if (!zoom || tile.duration || !['line', 'area'].includes(tile.mark) || columns[along] === 'text' || steps.length < 3) return children
  const at = (event: PointerEvent) => Math.min(Math.max(event.clientX - box.current!.getBoundingClientRect().left, plot.x), plot.x + plot.width)
  const place = (one: Cell) => (columns[along] === 'time' ? moment(one) : Number(one))
  const [first, last] = [place(steps[0]!), place(steps.at(-1)!)]
  const down = (event: PointerEvent) => {
    if (event.pointerType !== 'mouse' || event.button !== 0) return
    event.preventDefault()
    box.current!.setPointerCapture(event.pointerId)
    setDrag([at(event), at(event)])
  }
  const up = () => {
    setDrag(null)
    if (!drag || Math.abs(drag[1] - drag[0]) < 6) return
    const [from, to] = drag.toSorted((a, b) => a - b).map((x) => first + ((x - plot.x) / plot.width) * (last - first)) as [number, number]
    const under = steps.filter((one) => place(one) >= from && place(one) <= to)
    if (under.length > 1) zoom(under[0]!, under.at(-1)!)
  }
  return (
    <div ref={box} className="zoom" onPointerDown={down} onPointerMove={(event) => drag && setDrag([drag[0], at(event)])} onPointerUp={up} onPointerCancel={() => setDrag(null)}>
      {children}
      {drag && <i style={{ left: Math.min(...drag), width: Math.abs(drag[1] - drag[0]) }} />}
    </div>
  )
}

/** By series and then along the axis: a line runs in the order of its rows, and a stack piles up in it. */
function sort(rows: Row[], { tile, value, along, steps, series }: Frame): Row[] {
  const step = new Map(steps.map((one, at) => [one, at]))
  const nth = new Map(series.map((one, at) => [one, at]))
  const place = (row: Row) => (nth.get(seriesOf(tile, value, row)) ?? 0) * steps.length + (step.get(row[along] ?? null) ?? 0)
  return rows.map((row) => [place(row), row] as const).sort((a, b) => a[0] - b[0]).map(([, row]) => row)
}

function heightOf({ tile, sideways, steps, down, series }: Frame, panels: number, tall = 280): number {
  if (sideways) {
    const least = tile.mark === 'grouped' ? Math.max(34, series.length * 20) : 34
    return 48 + steps.length * Math.max(least, Math.min(60, (tall - 48) / steps.length))
  }
  if (tile.mark === 'cells') return 48 + down.length * rowOf(tile)[0]
  if (tile.mark === 'map') return Math.max(tall, panels > 1 ? 320 : 400)
  if (tile.mark === 'sankey') return Math.max(tall, 60 + steps.length * 26)
  return panels > 1 ? Math.min(tall, panels > 3 ? 190 : 240) : tall
}

/** The lowest that a chart can still be read at. */
function leastOf({ tile, sideways, steps, down, series }: Frame): number {
  if (sideways) return 48 + steps.length * (tile.mark === 'grouped' ? Math.max(20, series.length * 10) : 20)
  return tile.mark === 'cells' ? 48 + down.length * rowOf(tile)[1] : tile.mark === 'map' ? 180 : tile.mark === 'sankey' ? 40 + steps.length * 18 : 110
}

/** Which colour is which. The labels that no colour is left for come last, after one grey mark for them all, or one each where a click on it gives them another. */
function Legend({ frame, table: { colors, colored_by: columns = {} }, pick }: { frame: Frame } & Pick<Charted, 'table' | 'pick'>) {
  const { tile, value, kinds: colours, colour, patterns, id, lines } = frame
  const isPatterned = tile.pattern !== null && tile.pattern === tile.color
  const kinds = tile.color === null ? [tile.show === null ? value : nameOf(tile.show)] : colours
  const words = (kind: Cell) => label(kind, tile.color === null ? undefined : stepOf(tile, tile.color))
  const isGrey = (kind: Cell) => colour(String(kind)) === paint(null)
  const greys = kinds.filter(isGrey)
  return (
    <ul className="legend" aria-label={tile.color ?? 'What is drawn'}>
      {[...kinds.filter((kind) => !isGrey(kind)), ...greys].map((kind) => {
        const column = tile.color !== null && Object.hasOwn(columns, String(kind)) ? columns[String(kind)] : undefined
        const mark = isPatterned ? (
          <Swatch id={id} pattern={patterns.get(String(kind))!} color={colour(String(kind))} isLine={tile.mark === 'line'} />
        ) : (column || !isGrey(kind) || kind === greys[0]) && (
          <span className={tile.mark === 'line' ? 'dot line' : 'dot'} style={{ background: colour(String(kind)) }} />
        )
        return (
          <li key={String(kind)}>
            {column && (
              <Recolor label={String(kind)} words={words(kind)} column={column} chart={tile.color!} colors={colors} size={Object.values(columns).filter((one) => one === column).length}>
                {mark}
              </Recolor>
            )}
            {pick && tile.color !== null ? (
              <button title={`Show ${words(kind)} alone, or all again`} onClick={() => pick(String(kind))}>
                {!column && mark}
                {words(kind)}
              </button>
            ) : (
              <span>
                {!column && mark}
                {words(kind)}
              </span>
            )}
          </li>
        )
      })}
      {isPatterned && <Shared frame={frame} />}
      {!isPatterned && greys.length > 1 && (
        <li key="greys" className="note">
          {greys.length} are grey and look alike.{Object.hasOwn(columns, String(greys[0])) && ' Click the grey to choose a colour or a scale.'}
        </li>
      )}
      {lines.map(({ name, dash }) => (
        <li key={`line ${name}`}>
          <span>
            <svg width="20" height="4" aria-hidden="true">
              <path d="M0,2H20" stroke="var(--ink)" strokeWidth="2" strokeDasharray={dash} />
            </svg>
            {name}
          </span>
        </li>
      ))}
    </ul>
  )
}

/** What a legend says once two labels have the same pattern, and neither a colour nor a place of their own. */
function Shared({ frame: { tile, along, patterns, colour } }: { frame: Frame }) {
  const isLine = tile.mark === 'line'
  const looks = new Set([...patterns].map(([one, pattern]) => `${pattern} ${tile.pattern === tile.color ? colour(one) : ''}`))
  if (tile.pattern === along || tile.pattern === tile.facet || looks.size === patterns.size) return null
  return <li className="note">{`${patterns.size} share ${patternsFor(isLine)} ${isLine ? 'dashes' : 'textures'}, and some look alike.`}</li>
}

/** Which pattern is which, in no colour where the colours say something else. */
function Patterns({ frame }: { frame: Frame }) {
  const { tile, colour, patterns, id } = frame
  return (
    <ul className="legend" aria-label={tile.pattern!}>
      {[...patterns].map(([one, pattern]) => (
        <li key={one}>
          <span>
            <Swatch id={id} pattern={pattern} color={tile.color === null ? colour(one) : 'var(--dim)'} isLine={tile.mark === 'line'} />
            {label(one, stepOf(tile, tile.pattern!))}
          </span>
        </li>
      ))}
      <Shared frame={frame} />
    </ul>
  )
}

/** The largest round number there is a circle for, and a tenth of it, as large as they are on the map. */
function Sizes({ frame }: { frame: Frame }) {
  const most = sizeOf(frame)
  if (most === 0) return null
  const ten = 10 ** Math.floor(Math.log10(most))
  const round = [5, 2, 1].find((one) => one * ten <= most)! * ten
  const flows = frame.tile.to !== null
  const across = (amount: number) => 2 * frame.widest * Math.sqrt(shareOf(frame, amount))
  const signed = frame.tile.color === null && frame.low < 0 && (!flows || frame.tile.against !== null)
  return (
    <div className="scale sizes">
      {[round / 10, round].map((one) => (
        <span key={one}>
          {flows ? <b className="long" style={{ width: 28, height: thick(frame, one) }} /> : <b style={{ width: across(one), height: across(one) }} />}
          {tick(one)} {frame.tile.unit}
        </span>
      ))}
      {signed &&
        ['blue', 'orange'].map((hue) => (
          <span key={hue}>
            <span className="dot" style={{ background: paint(hue) }} />
            {hue === 'blue' ? 'above' : 'below'} zero
          </span>
        ))}
    </div>
  )
}

function Ramp({ frame }: { frame: Frame }) {
  const [first, last] = frame.around ? [-sizeOf(frame), sizeOf(frame)] : [frame.low, frame.high]
  return (
    <div className="scale">
      {quantity(first)}
      <i className={frame.around ? 'around' : undefined} />
      {quantity(last)} {frame.tile.unit}
    </div>
  )
}
