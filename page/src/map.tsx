/**
 * A tile whose labels have places: a circle at each, or an arrow from one to another, over the land and its borders.
 *
 * The borders come with the page, so a map asks nobody else for anything. They are most of a megabyte, which a page
 * without a map does not load.
 */
import { defineChart, text } from '@tanstack/charts'
import { geoShape } from '@tanstack/charts/geo'
import { Chart } from '@tanstack/charts/react'
import { scaleLinear } from '@tanstack/charts/scales/linear'
import { geoIdentity, geoStream, type GeoPermissibleObjects } from 'd3-geo'
import { useMemo } from 'react'
import { feature, mesh } from 'topojson-client'
import type { GeometryCollection, Topology } from 'topojson-specification'
import atlas from 'world-atlas/countries-50m.json'

import type { Cell, DrawnRows, Row } from './api'
import { NOISE, shade, shareOf, type Frame } from './chart'
import { BARE, thick, type Found, type Spot } from './flows'
import { label, quantity } from './format'
import { arrow, flat, slice } from './outlines'
import { stepOf } from './steps'
import { nameOf } from './view'

const world = atlas as unknown as Topology<{ countries: GeometryCollection; land: GeometryCollection }>
const LAND = feature(world, world.objects.land)
const LINES = mesh(world, world.objects.countries)

type Place = Spot
export interface Stop {
  name: string
  at: Place
}
type Placed = NonNullable<DrawnRows['places']>
interface Box {
  x: number
  y: number
  width: number
  height: number
}

/** What stands at one place: its numbers, the parts of a pie one by one, and how large and in which colour it is drawn. */
interface Stand {
  name: string
  at: Place
  parts: { kind: string; name: string; amount: number; colour: string }[]
  together: number
  radius: number
  /** Whether it is a shade, of which the lightest is hardly another than the land, and has a line around it. */
  shaded: boolean
}

interface Ground {
  size: string
  projection: ReturnType<typeof flat>
  land: GeoPermissibleObjects
  borders: GeoPermissibleObjects
}
const GROUNDS = new WeakMap<Place[], Ground>()

/** The land and the borders under *places*, in pixels. The panels of a tile have the same places and the same size, so they share one. */
function grounded(places: Place[], width: number, height: number, margin: number): Ground {
  const size = `${width}|${height}`
  const last = GROUNDS.get(places)
  if (last?.size === size) return last
  const projection = flat(places, width, height, margin)
  const lines = (shape: GeoPermissibleObjects) => {
    const found: Spot[][] = []
    const none = () => {}
    geoStream(shape, projection.stream({ point: (x, y) => found.at(-1)!.push([x, y]), lineStart: () => found.push([]), lineEnd: none, polygonStart: none, polygonEnd: none }))
    return found
  }
  const ground: Ground = {
    size,
    projection,
    land: { type: 'Polygon', coordinates: lines(LAND).map((ring) => [...ring, ring[0]!]) },
    borders: { type: 'MultiLineString', coordinates: lines(LINES) },
  }
  GROUNDS.set(places, ground)
  return ground
}

const isOne = (a: Place, b: Place) => a[0] === b[0] && a[1] === b[1]

const [FONT, WIDE] = [11, 6]

/** A name beside each circle where it covers no other circle and no other name, and the least of *others*, the largest circle first. `off` is how far it is from its place. */
function names(spots: { name: string; at: Place; radius: number; x: number; y: number }[], width: number, height: number, others: Box[]) {
  const taken = spots.map(({ radius, x, y }) => ({ x: x - radius, y: y - radius, width: 2 * radius, height: 2 * radius }))
  const meet = (one: Box, other: Box) => one.x + one.width >= other.x && other.x + other.width >= one.x && one.y + one.height >= other.y && other.y + other.height >= one.y
  const isFree = (one: Box, own: number) =>
    one.x >= 0 && one.y >= 0 && one.x + one.width <= width && one.y + one.height <= height && taken.every((other, at) => at === own || !meet(one, other))
  const covered = (one: Box) => others.filter((other) => meet(one, other)).length
  return spots.flatMap(({ name, at, radius, x, y }, own) => {
    const [long, high, off] = [name.length * WIDE, FONT + 2, radius + 3]
    const slant = off * Math.SQRT1_2
    const [beside] = [
      { x: x - long / 2, y: y + off, width: long, height: high },
      { x: x - long / 2, y: y - off - high, width: long, height: high },
      { x: x + off, y: y - high / 2, width: long, height: high },
      { x: x - off - long, y: y - high / 2, width: long, height: high },
      { x: x + slant, y: y + slant, width: long, height: high },
      { x: x + slant, y: y - slant - high, width: long, height: high },
      { x: x - slant - long, y: y + slant, width: long, height: high },
      { x: x - slant - long, y: y - slant - high, width: long, height: high },
    ].filter((one) => isFree(one, own)).sort((a, b) => covered(a) - covered(b)) // prettier-ignore
    if (!beside) return []
    taken.push(beside)
    const middle = { x: beside.x + long / 2, y: beside.y + high / 2 }
    return [{ name, at, ...middle, off: [middle.x - x, middle.y - y] as const }]
  })
}

/** What runs from one place to another, and how its arrow looks. Two can run the same way, so `key` has the ends of the row. */
interface Run {
  key: string
  /** The names of the two, and the number. */
  ends: [string, string]
  amount: number
  from: Place
  to: Place
  wide: number
  side: -1 | 0 | 1
  colour: string
  found: Pick<Found, 'title' | 'rows'>
}

/** A tile whose rows run from one place to another. A number below zero runs the other way, but for a price or a change, whose colour says so. */
function running(frame: Frame, rows: Row[], places: Placed, print: (some: number) => string): Run[] {
  const { tile, value, isRate } = frame
  const [x, to] = [tile.x!, tile.to!]
  const ends = (row: Row) => `${row[x]}|${row[to]}`
  const both = new Set(rows.map(ends))
  const runs = rows.flatMap((row): Run[] => {
    const amount = row[value] as number
    const [from, end] = [places[x]!.at[String(row[x])], places[to]!.at[String(row[to])]]
    if (!from || !end || isOne(from, end) || (!isRate && shareOf(frame, amount) <= NOISE)) return []
    const turned = amount < 0 && !isRate && !tile.against
    const names = [x, to].map((column) => label(row[column], stepOf(tile, column))) as [string, string]
    const [first, last] = names
    const colour = isRate ? shade(frame, amount) : amount < 0 && !turned ? 'var(--orange)' : 'var(--blue)'
    const wide = thick(frame, amount)
    return [{
      key: names.join(' to '), ends: turned ? [last, first] : names, amount: turned ? -amount : amount, from: turned ? end : from, to: turned ? from : end, wide, side: both.has(`${row[to]}|${row[x]}`) ? (turned ? -1 : 1) : 0, colour,
      found: { title: (turned ? names.toReversed() : names).join(' to '), rows: [{ label: tile.show === null ? value : nameOf(tile.show), value: print(turned ? -amount : amount), color: colour }] },
    }] // prettier-ignore
  })
  return runs.sort((a, b) => b.wide - a.wide)
}

function spotted({ tile, value, along, isRate, kinds, colour, widest, ...frame }: Frame, rows: Row[], places: Placed[string]['at']): Stand[] {
  const spots = new Map<Cell, Stand>()
  for (const kind of tile.color === null ? [null] : kinds)
    for (const row of rows) {
      const [one, amount] = [row[along] ?? null, row[value] as number]
      const at = places[String(one)]
      if (!at || (kind !== null && (row[tile.color!] !== kind || amount < 0))) continue
      const spot = spots.get(one) ?? { name: label(one, stepOf(tile, along)), at, parts: [], together: 0, radius: 0, shaded: isRate }
      const paint = kind !== null ? colour(String(kind)) : isRate ? shade(frame, amount) : amount < 0 ? 'var(--orange)' : 'var(--blue)'
      spot.parts.push({ kind: String(kind), name: kind === null ? (tile.show === null ? value : nameOf(tile.show)) : label(kind, stepOf(tile, tile.color!)), amount, colour: paint })
      spot.together += amount
      spots.set(one, spot)
    }
  for (const spot of spots.values()) spot.radius = isRate ? Math.min(11, widest) : widest * Math.sqrt(shareOf(frame, spot.together))
  return [...spots.values()].sort((a, b) => b.radius - a.radius)
}

interface Shown {
  frame: Frame
  rows: Row[]
  places: Placed
  /** Every label there is with its place, and the places alone, so that a filter moves no map. */
  stops: Stop[]
  around: Place[]
}

/** What stands on a map of this size, and where: the land, a circle or a pie at each place or the arrows between them, and the names. */
export function laid({ frame, rows, places, stops, around }: Shown, width: number, height: number) {
  const { unit, against, x, to } = frame.tile
  const print = (some: number) => `${against && some > 0 ? '+' : ''}${quantity(some + 0)} ${unit}`.trimEnd()
  const { projection, ...ground } = grounded(around, width, height, frame.widest + 6)
  const placed = <T extends { at: Place }>(one: T) => ({ ...one, x: projection(one.at)![0], y: projection(one.at)![1] })
  const spots = to !== null ? [] : spotted(frame, rows, places[x!]!.at).map((spot) => {
    const { name, parts, together } = spot
    const each = parts.map((part) => ({ label: part.name, value: print(part.amount), color: part.colour }))
    return { ...placed(spot), found: { title: name, rows: parts.length > 1 ? [...each, { label: 'together', value: print(together) }] : each, line: [projection(spot.at)!], wide: 2 * spot.radius } }
  }) // prettier-ignore
  const arrows = to === null ? [] : running(frame, rows, places, print).map((run) => {
    const shape = arrow(projection(run.from)!, projection(run.to)!, run.wide, run.side)
    return { ...run, shape, found: { ...run.found, line: shape.coordinates[0] as Spot[], wide: 0, isFilled: true } }
  }) // prettier-ignore
  const dots = to === null ? [] : stops.map((one) => ({ ...placed(one), radius: 3 }))
  const covered = arrows.flatMap(({ found: { line }, wide }) => {
    const [[leftX, leftY], , , [bx, by], , , [rightX, rightY]] = line as [Spot, Spot, Spot, Spot, Spot, Spot, Spot]
    const [ax, ay] = [(leftX + rightX) / 2, (leftY + rightY) / 2]
    const count = Math.max(2, Math.ceil(Math.hypot(bx - ax, by - ay) / 12))
    return Array.from({ length: count + 1 }, (_, at) => ({ x: ax + ((bx - ax) * at) / count - wide / 2, y: ay + ((by - ay) * at) / count - wide / 2, width: wide, height: wide }))
  })
  return { ground, spots, arrows, dots, named: names(to === null ? spots : dots, width, height, covered) }
}

/** What is in pixels already. */
const pixels = () => geoIdentity()
const point = (x: number, y: number) => ({ type: 'Point' as const, coordinates: [x, y] })

/** A circle, which the pointer finds, with a ring that keeps it apart from what is under it. That of a pie is under its slices, and not seen. */
function standing({ name, at, x, y, parts, together, radius, shaded, found }: ReturnType<typeof laid>['spots'][number]) {
  const some = shaded ? parts : parts.filter(({ amount }) => amount !== 0)
  const isPie = some.length > 1
  const ring = shaded || some.length === 0 ? 'var(--field)' : 'var(--land)'
  let done = 0
  const slices = some.map((part) => ({ ...slice(x, y, radius, done, (done += part.amount / together)), ...part }))
  return [
    geoShape([{ ...point(x, y), ...found }], {
      id: `spot|${name}`, key: () => name, className: 'spot', projection: pixels, anchor: () => at, r: some.length === 0 ? 3 : radius,
      fill: some[0]?.colour ?? 'var(--land)', fillOpacity: isPie ? 0 : 1, stroke: isPie ? 'none' : ring, strokeWidth: shaded ? 1 : 1.5,
    }),
    geoShape(isPie ? slices : [], { id: `pie|${name}`, key: 'name', className: 'pie', projection: pixels, anchor: () => at, fill: ({ colour }) => colour, stroke: ring, strokeWidth: 1 }),
  ] // prettier-ignore
}

export default function Places({ height, title, ...shown }: Shown & { height: number; title: string }) {
  const { frame, rows, places, stops, around } = shown
  const definition = useMemo(
    () =>
      defineChart({
        chart: ({ width, height }) => {
          const { ground, spots, arrows, dots, named } = laid({ frame, rows, places, stops, around }, width, height)
          const under = { key: ({ type }: GeoPermissibleObjects) => type, projection: pixels, anchor: (): Spot => [0, 0] }
          return {
            marks: [
              geoShape([ground.land], { ...under, id: 'land', fill: 'var(--land)' }),
              geoShape([ground.borders], { ...under, id: 'borders', stroke: 'var(--shore)', strokeWidth: 1 }),
              geoShape(arrows.map((one) => ({ ...one, ...one.shape, ...one.found })), {
                id: 'arrows', key: 'key', className: 'arrows', projection: pixels, anchor: ({ from }) => from, fill: ({ colour }) => colour, stroke: frame.isRate ? 'var(--field)' : 'var(--land)', strokeWidth: 1,
              }),
              ...spots.flatMap(standing),
              geoShape(dots.map(({ x, y, name, at }) => ({ ...point(x, y), key: `${name}|${at.join()}` })), { id: 'dots', key: 'key', projection: pixels, anchor: () => [0, 0], r: 3, fill: 'var(--field)', stroke: 'var(--land)', strokeWidth: 1.5 }),
              text(named, { id: 'names', key: ({ name, at }) => `${name}|${at.join()}`, x: 'x', y: 'y', text: 'name', fontSize: FONT, fill: 'var(--ink)' }),
            ],
            scales: { x: { scale: scaleLinear().domain([0, width]), axis: false }, y: { scale: scaleLinear().domain([height, 0]), axis: false } },
            guides: false,
            margin: 0,
          } // prettier-ignore
        },
        ...BARE,
      }),
    [frame, rows, places, stops, around],
  )
  return <Chart definition={definition} height={height} ariaLabel={title} />
}
