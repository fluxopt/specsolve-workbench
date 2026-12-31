/**
 * A tile whose labels have places: a circle at each, or an arrow from one to another, over the land and its borders.
 *
 * The borders come with the page, so a map asks nobody else for anything. They are most of a megabyte, which a page
 * without a map does not load.
 */
import { defineChart, type ChartPoint, type SceneNode } from '@tanstack/charts'
import { createMarkWithScaleValues } from '@tanstack/charts/mark/scale-values'
import { Chart } from '@tanstack/charts/react'
import { tooltip } from '@tanstack/charts/tooltip'
import { geoAzimuthalEqualArea, geoCentroid, geoCircle, geoDistance, geoPath } from 'd3-geo'
import { useMemo } from 'react'
import { feature, mesh } from 'topojson-client'
import type { GeometryCollection, Topology } from 'topojson-specification'
import atlas from 'world-atlas/countries-50m.json'

import type { Cell, Drawing, Row } from './api'
import { NOISE, shade, shareOf, type Frame } from './chart'
import { arrow, pointOf, thick, type Found } from './flows'
import { label, quantity } from './format'
import { stepOf } from './steps'
import { nameOf } from './view'

const world = atlas as unknown as Topology<{ countries: GeometryCollection; land: GeometryCollection }>
const LAND = feature(world, world.objects.land)
const LINES = mesh(world, world.objects.countries)

export type Place = [number, number]
export interface Stop {
  name: string
  at: Place
}
type Placed = NonNullable<Drawing['places']>
interface Box {
  x: number
  y: number
  width: number
  height: number
}

/** What stands at one place: its numbers, the parts of a pie one by one, and how large and in which colour it is drawn. */
interface Spot {
  name: string
  at: Place
  parts: { name: string; amount: number; colour: string }[]
  together: number
  radius: number
  /** Whether it is a shade, of which the lightest is hardly another than the land, and has a line around it. */
  shaded: boolean
}

/** The middle of *places* on the globe. Two that are opposite each other have none, so it is halfway along the way between. */
function middleOf(places: Place[]): Place {
  const [lon, lat] = geoCentroid({ type: 'MultiPoint', coordinates: places })
  return Number.isNaN(lon) ? [places[0]![0] + 90, 0] : [lon, lat]
}

/**
 * The part of the globe that has *places*, flat, with areas as they are and north up at its middle.
 *
 * It shows a hundred kilometres around a single place, because one point alone has no size to fit. What is farther from
 * the middle than the corners are is left out before it is flat, so a map of a country does not work through the world.
 */
function projected(places: Place[], { x, y, width, height }: Box, margin: number) {
  const all = { type: 'MultiPoint' as const, coordinates: places }
  const middle = middleOf(places)
  const inset = Math.max(0, Math.min(margin, Math.min(width, height) / 2 - 1))
  const near = geoCircle().center(middle).radius(1)()
  const flat = geoAzimuthalEqualArea()
    .rotate([-middle[0], -middle[1]])
    .precision(0)
    .fitExtent([[x + inset, y + inset], [x + width - inset, y + height - inset]], { type: 'GeometryCollection', geometries: [all, near] }) // prettier-ignore
  const corners = [x, x + width].flatMap((left) => [y, y + height].map((top) => flat.invert!([left, top]) as Place))
  const far = (Math.max(...corners.map((one) => geoDistance(middle, one))) / Math.PI) * 180 * 1.05
  return flat.clipAngle(Math.min(far, 179.999)).clipExtent([[x, y], [x + width, y + height]]) // prettier-ignore
}

interface Ground {
  box: string
  projection: ReturnType<typeof projected>
  nodes: SceneNode[]
}
const GROUNDS = new WeakMap<Place[], Ground>()

/** The land and the borders in *box*. The panels of a tile have the same *places* and the same box, so they share one drawing. */
function grounded(places: Place[], box: Box, margin: number): Ground {
  const of = [box.x, box.y, box.width, box.height].join()
  const last = GROUNDS.get(places)
  if (last?.box === of) return last
  const projection = projected(places, box, margin)
  const path = geoPath(projection)
  const ground: Ground = {
    box: of,
    projection,
    nodes: [
      { kind: 'area', key: 'land', points: [], path: path(LAND) ?? '', style: { fill: 'var(--land)' } },
      { kind: 'area', key: 'lines', points: [], path: path(LINES) ?? '', style: { fill: 'none', stroke: 'var(--shore)', strokeWidth: 1, lineJoin: 'round' } },
    ],
  }
  GROUNDS.set(places, ground)
  return ground
}

const isOne = (a: Place, b: Place) => a[0] === b[0] && a[1] === b[1]

const turn = 2 * Math.PI

/** A slice of a pie from one share of the turn to another, clockwise from the top. */
function slice(x: number, y: number, r: number, from: number, to: number): string {
  const point = (one: number) => `${x + r * Math.sin(one * turn)},${y - r * Math.cos(one * turn)}`
  return `M${x},${y}L${point(from)}A${r},${r} 0 ${to - from > 0.5 ? 1 : 0} 1 ${point(to)}Z`
}

/** The circle of *spot*, or its pie, with a ring that keeps it apart from what is under it. */
function drawn({ name, parts, together, radius, shaded }: Spot, x: number, y: number): SceneNode[] {
  const ring = shaded ? { stroke: 'var(--field)', strokeWidth: 1 } : { stroke: 'var(--land)', strokeWidth: 1.5 }
  const some = shaded ? parts : parts.filter(({ amount }) => amount !== 0)
  if (some.length === 0) return [{ kind: 'dot', key: name, x, y, radius: 3, style: { fill: 'var(--land)', stroke: 'var(--field)', strokeWidth: 1.5 } }]
  if (some.length === 1) return [{ kind: 'dot', key: name, x, y, radius, style: { fill: some[0]!.colour, ...ring } }]
  let done = 0
  return some.map((part) => {
    const from = done
    done += part.amount / together
    return { kind: 'area', key: `${name}|${part.name}`, points: [], path: slice(x, y, radius, from, done), style: { fill: part.colour, ...ring, strokeWidth: 1, lineJoin: 'round' } }
  })
}

const [FONT, WIDE] = [11, 6]

/** A name beside each circle where it covers no other circle and no other name, and the least of *others*, the largest circle first. */
function names(spots: { spot: Pick<Spot, 'name' | 'radius'>; x: number; y: number }[], box: Box, others: Box[] = []): SceneNode[] {
  const taken = spots.map(({ spot, x, y }) => ({ x: x - spot.radius, y: y - spot.radius, width: 2 * spot.radius, height: 2 * spot.radius }))
  const meet = (one: Box, other: Box) => one.x + one.width >= other.x && other.x + other.width >= one.x && one.y + one.height >= other.y && other.y + other.height >= one.y
  const isFree = (one: Box, own: number) =>
    one.x >= box.x && one.y >= box.y && one.x + one.width <= box.x + box.width && one.y + one.height <= box.y + box.height && taken.every((other, at) => at === own || !meet(one, other))
  const covered = (one: Box) => others.filter((other) => meet(one, other)).length
  return spots.flatMap(({ spot, x, y }, own) => {
    const [width, height, off] = [spot.name.length * WIDE, FONT + 2, spot.radius + 3]
    const slant = off * Math.SQRT1_2
    const [beside] = [
      { x: x - width / 2, y: y + off, width, height },
      { x: x - width / 2, y: y - off - height, width, height },
      { x: x + off, y: y - height / 2, width, height },
      { x: x - off - width, y: y - height / 2, width, height },
      { x: x + slant, y: y + slant, width, height },
      { x: x + slant, y: y - slant - height, width, height },
      { x: x - slant - width, y: y + slant, width, height },
      { x: x - slant - width, y: y - slant - height, width, height },
    ].filter((one) => isFree(one, own)).sort((a, b) => covered(a) - covered(b)) // prettier-ignore
    if (!beside) return []
    taken.push(beside)
    return [{ kind: 'label', key: `name|${spot.name}`, x: beside.x + width / 2, y: beside.y + height / 2, text: spot.name, anchor: 'middle', baseline: 'middle', fontSize: FONT, style: { fill: 'var(--ink)' } }]
  })
}

/** What runs from one place to another, and how its arrow looks. Two can run the same way, so `key` has the ends of the row. */
interface Run {
  key: string
  from: Place
  to: Place
  wide: number
  side: -1 | 0 | 1
  colour: string
  shaded: boolean
  found: Found
}

/** A tile whose rows run from one place to another. A number below zero runs the other way, but for a price or a change, whose colour says so. */
function running(frame: Frame, rows: Row[], places: Placed, said: (some: number) => string): Run[] {
  const { tile, value, rate } = frame
  const [x, to] = [tile.x!, tile.to!]
  const ends = (row: Row) => `${row[x]}|${row[to]}`
  const both = new Set(rows.map(ends))
  const runs = rows.flatMap((row): Run[] => {
    const amount = row[value] as number
    const [from, end] = [places[x]!.at[String(row[x])], places[to]!.at[String(row[to])]]
    if (!from || !end || isOne(from, end) || (!rate && shareOf(frame, amount) <= NOISE)) return []
    const turned = amount < 0 && !rate && !tile.against
    const names = [x, to].map((column) => label(row[column], stepOf(tile, column)))
    const colour = rate ? shade(frame, amount) : amount < 0 && !turned ? 'var(--orange)' : 'var(--blue)'
    const wide = thick(frame, amount)
    return [{
      key: names.join(' to '), from: turned ? end : from, to: turned ? from : end, wide, side: both.has(`${row[to]}|${row[x]}`) ? (turned ? -1 : 1) : 0, colour, shaded: rate,
      found: { title: (turned ? names.toReversed() : names).join(' to '), rows: [{ label: tile.show === null ? value : nameOf(tile.show), value: said(turned ? -amount : amount), color: colour }] },
    }] // prettier-ignore
  })
  return runs.sort((a, b) => b.wide - a.wide)
}

/** The arrows of *runs*, the widest at the bottom, and a dot with its name at each of the places that they can run between. */
function arrows(id: string, runs: Run[], stops: Stop[], projection: Ground['projection'], box: Box) {
  const drawn = runs.map((run, at) => {
    const shape = arrow(projection(run.from)!, projection(run.to)!, run.wide, run.side)
    return { ...run, ...shape, point: pointOf(id, run.found, at, shape.along[shape.along.length >> 1]!, run.colour) }
  })
  const nodes: SceneNode[] = drawn.map(({ key, corners, colour, shaded, point }) => ({
    kind: 'area', key, className: 'arrow', points: corners, interaction: { point }, style: { fill: colour, stroke: shaded ? 'var(--field)' : 'var(--land)', strokeWidth: 1, lineJoin: 'round' },
  })) // prettier-ignore
  const dots = stops.map(({ name, at }) => ({ spot: { name, radius: 3 }, x: projection(at)![0], y: projection(at)![1] }))
  const covered = drawn.flatMap(({ along, wide }) => along.map(([x, y]) => ({ x: x - wide / 2, y: y - wide / 2, width: wide, height: wide })))
  return {
    nodes: [...nodes, ...dots.map(({ spot, x, y }): SceneNode => ({ kind: 'dot', key: `at|${spot.name}`, x, y, radius: 3, style: { fill: 'var(--field)', stroke: 'var(--land)', strokeWidth: 1.5 } })), ...names(dots, box, covered)],
    points: drawn.map(({ point }) => point),
  }
}

function spotted({ tile, value, along, rate, kinds, colour, widest, ...frame }: Frame, rows: Row[], places: Placed[string]['at']): Spot[] {
  const spots = new Map<Cell, Spot>()
  for (const kind of tile.color === null ? [null] : kinds)
    for (const row of rows) {
      const [one, amount] = [row[along] ?? null, row[value] as number]
      const at = places[String(one)]
      if (!at || (kind !== null && (row[tile.color!] !== kind || amount < 0))) continue
      const spot = spots.get(one) ?? { name: label(one, stepOf(tile, along)), at, parts: [], together: 0, radius: 0, shaded: rate }
      const paint = kind !== null ? colour(String(kind)) : rate ? shade(frame, amount) : amount < 0 ? 'var(--orange)' : 'var(--blue)'
      spot.parts.push({ name: kind === null ? (tile.show === null ? value : nameOf(tile.show)) : label(kind, stepOf(tile, tile.color!)), amount, colour: paint })
      spot.together += amount
      spots.set(one, spot)
    }
  for (const spot of spots.values()) spot.radius = rate ? Math.min(11, widest) : widest * Math.sqrt(shareOf(frame, spot.together))
  return [...spots.values()].sort((a, b) => b.radius - a.radius)
}

interface Mapped {
  frame: Frame
  rows: Row[]
  places: Placed
  /** Every label there is with its place, and the places alone, so that a filter moves no map. */
  stops: Stop[]
  around: Place[]
  height: number
  title: string
}

export default function Places({ frame, rows, places, stops, around, height, title }: Mapped) {
  const definition = useMemo(() => {
    const { unit, against, x, to } = frame.tile
    const said = (some: number) => `${against && some > 0 ? '+' : ''}${quantity(some + 0)} ${unit}`.trimEnd()
    const [spots, runs] = to === null ? [spotted(frame, rows, places[x!]!.at), []] : [[], running(frame, rows, places, said)]
    const found = ({ name, parts, together }: Spot): Found => {
      const each = parts.map((part) => ({ label: part.name, value: said(part.amount), color: part.colour }))
      return { title: name, rows: parts.length > 1 ? [...each, { label: 'together', value: said(together) }] : each }
    }
    const mark = createMarkWithScaleValues<Found, number, number, never, never>(({ markIndex }) => {
      const id = `map-${markIndex}`
      return {
        id,
        channels: {},
        render: ({ chart }) => {
          const { projection, nodes } = grounded(around, chart, frame.widest + 6)
          if (to !== null) {
            const over = arrows(id, runs, stops, projection, chart)
            return { nodes: [...nodes, ...over.nodes], points: over.points }
          }
          const stand = spots.map((spot) => ({ spot, x: projection(spot.at)![0], y: projection(spot.at)![1] }))
          const points = stand.map(({ spot, x, y }, at) => pointOf(id, found(spot), at, [x, y], spot.parts[0]!.colour))
          const spotsDrawn: SceneNode[] = stand.map(({ spot, x, y }) => ({ kind: 'group', key: spot.name, className: 'spot', ariaHidden: true, children: drawn(spot, x, y) }))
          return { nodes: [...nodes, ...spotsDrawn, ...names(stand, chart)], points }
        },
      }
    })
    return defineChart({
      marks: [mark],
      scales: { x: null, y: null },
      margin: 0,
      focus: 'nearest',
      tooltip: { use: tooltip, content: ([point]: readonly ChartPoint<Found, number, number>[]) => ({ title: point!.datum.title, rows: point!.datum.rows }) },
    })
  }, [frame, rows, places, stops, around])
  return <Chart definition={definition} height={height} ariaLabel={title} />
}
