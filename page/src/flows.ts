/** What runs from one label to another, as an arrow on a map or a ribbon of a Sankey. */
import type { ChartFocusResolveContext, ChartPoint } from '@tanstack/charts'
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

export type Spot = [number, number]

/** A thing that the pointer can be on: what the tooltip says of it, and where it is, in pixels. */
export interface Found {
  title: string
  rows: { label: string; value: string; color?: string }[]
  /** A line along its middle, or all the way around it, where it `isFilled`. */
  line: Spot[]
  wide: number
  isFilled?: boolean
}

/** How far *x* and *y* are from a thing, which is nothing on it. */
function away({ line, wide, isFilled = false }: Found, x: number, y: number): number {
  const edges = line.map((to, at) => [line[Math.max(0, at - 1)]!, to] as const)
  const crossed = edges.filter(([[ax, ay], [bx, by]]) => ay > y !== by > y && x < ax + ((bx - ax) * (y - ay)) / (by - ay))
  if (isFilled && crossed.length % 2 === 1) return 0
  const far = edges.map(([[ax, ay], [bx, by]]) => {
    const [across, down] = [bx - ax, by - ay]
    const share = Math.max(0, Math.min(1, ((x - ax) * across + (y - ay) * down) / (across ** 2 + down ** 2 || 1)))
    return Math.hypot(ax + share * across - x, ay + share * down - y)
  })
  return Math.max(0, Math.min(...far) - wide / 2)
}

/** The things of a chart. The land and the names are none, and are passed over. */
const things = <P extends ChartPoint>(points: readonly P[]) => points.filter(({ datum }) => (datum as Partial<Found>).line !== undefined)

/** A chart without axes, of which the pointer finds the thing that it is on, the upper one of two, or else the nearest. */
export const BARE = {
  focus: {
    resolve: <P extends ChartPoint>(points: readonly P[], { x, y, maxDistance }: ChartFocusResolveContext) => {
      const some = things(points)
      const far = some.map(({ datum }) => away(datum as Found, x, y))
      const least = Math.min(...far)
      return least <= maxDistance ? [some[far.lastIndexOf(least)]!] : []
    },
    group: <P extends ChartPoint>(_: readonly P[], { point }: { point: P }) => [point],
    navigation: <P extends ChartPoint>(points: readonly P[]) => things(points).sort((a, b) => a.x - b.x || a.y - b.y),
  },
  tooltip: { use: tooltip, content: ([point]: readonly ChartPoint[]) => ({ title: (point!.datum as Found).title, rows: (point!.datum as Found).rows }) },
}
