/** What runs from one label to another, as an arrow on a map or a ribbon of a Sankey. */
import type { ChartPoint } from '@tanstack/charts'
import { tooltip } from '@tanstack/charts/tooltip'

import type { Labels, Row } from './api'
import { NOISE, sizeOf, type Frame } from './chart'
import { label } from './format'
import { stepOf } from './steps'

export interface Flow {
  from: string
  to: string
  amount: number
}

/**
 * The ribbons that *rows* are: what is more than nothing, from one name to another.
 *
 * Below zero, a flow of an entry runs the other way, where both of its ends can be either. The names of a view are a chain,
 * in which nothing can turn around, so `below` counts what is left out.
 */
export function flowing({ tile, value }: Frame, rows: Row[], labels: Labels): { flows: Flow[]; below: number } {
  const least = Math.max(0, ...rows.map((row) => Math.abs(row[value] as number))) * NOISE
  const turns = (row: Row) => tile.show !== null && labels[tile.x!]?.includes(row[tile.to!] ?? null) && labels[tile.to!]?.includes(row[tile.x!] ?? null)
  const some = rows.filter((row) => Math.abs(row[value] as number) > least)
  const flows = some.flatMap((row) => {
    const amount = row[value] as number
    const [from, to] = [tile.x!, tile.to!].map((column) => label(row[column], stepOf(tile, column))) as [string, string]
    return amount > 0 ? [{ from, to, amount }] : turns(row) ? [{ from: to, to: from, amount: -amount }] : []
  })
  return { flows, below: some.length - flows.length }
}

/** How wide the arrow of *amount* is on a map, in pixels: a price or a share has a shade, and all arrows one width. */
export const thick = (frame: Frame, amount: number) => (frame.isRate ? 5 : Math.max(1.5, (0.6 * frame.widest * Math.abs(amount)) / (sizeOf(frame) || 1)))

/** What the tooltip says of a thing that the pointer is on. */
export interface Found {
  title: string
  rows: { label: string; value: string; color?: string }[]
}

export const pointOf = (markId: string, datum: Found, datumIndex: number, [x, y]: Spot, color: string): ChartPoint<Found, number, number> => ({
  key: `${datumIndex}|${datum.title}`, markId, group: null, groupLabel: markId, datum, datumIndex, xValue: x, yValue: y, x, y, color,
}) // prettier-ignore

/** A chart without axes, of which the thing nearest to the pointer says what it is. */
export const BARE = {
  scales: { x: null, y: null },
  margin: 0,
  focus: 'nearest',
  tooltip: { use: tooltip, content: ([point]: readonly ChartPoint<Found, number, number>[]) => ({ title: point!.datum.title, rows: point!.datum.rows }) },
} as const

export type Spot = readonly [number, number]

/**
 * The outline of an arrow, *wide* pixels wide, that stops short of the dots at its ends, and the line along its middle.
 *
 * *side* moves it off the line between them: 1 to its right and -1 to its left, so that two directions lie beside each other.
 */
export function arrow([ax, ay]: Spot, [bx, by]: Spot, wide: number, side: -1 | 0 | 1): { corners: Spot[]; along: Spot[] } {
  const far = Math.hypot(bx - ax, by - ay)
  const [ux, uy] = [(bx - ax) / far, (by - ay) / far]
  const gap = Math.min(7, far / 4)
  const at = (along: number, off: number): Spot => [ax + ux * along - uy * (off + side * (wide / 2 + 1)), ay + uy * along + ux * (off + side * (wide / 2 + 1))]
  const [start, tip] = [gap, far - gap]
  const barb = wide / 2 + 3.5
  const neck = Math.max(start, tip - barb * 1.5)
  const corners = [at(start, -wide / 2), at(neck, -wide / 2), at(neck, -barb), at(tip, 0), at(neck, barb), at(neck, wide / 2), at(start, wide / 2)]
  const count = Math.max(2, Math.ceil((tip - start) / 12))
  return { corners, along: Array.from({ length: count + 1 }, (_, one) => at(start + ((tip - start) * one) / count, 0)) }
}
