/** A tile of what runs from one name to another: a ribbon each, as wide as its number, with the names where they end. */
import { defineChart, link, rect, text } from '@tanstack/charts'
import { d3Curve } from '@tanstack/charts/d3/shape'
import { sankeyDiagram, type SankeyLink, type SankeyNode } from '@tanstack/charts/network/sankey'
import { Chart } from '@tanstack/charts/react'
import { scaleOrdinal } from '@tanstack/charts/scales/ordinal'
import { curveBumpX } from 'd3-shape'
import { useMemo } from 'react'

import type { Tile } from './api'
import { BARE, type Flow, type Found, type Spot } from './flows'
import { brief, quantity } from './format'
import { nameOf } from './view'

interface End {
  id: string
  name: string
}
type Box = SankeyNode<End, Flow, string>
type Drawn = SankeyLink<End, Flow, string>

/** The narrowest that names may stand above each other, in pixels, and how wide a letter is. */
const [APART, FONT, LETTER] = [14, 11, 6.2]
/** The room above and below, which half of a name needs beside a thin end. */
const EDGE = 8

/** The ends of *flows*. Of an entry, a name on the left is another than the same name on the right. */
function graph(tile: Tile, flows: Flow[]): { ends: End[]; ribbons: Flow[] } {
  const [left, right] = tile.show === null ? ['', ''] : ['from ', 'to ']
  const ribbons = flows.map(({ from, to, amount }) => ({ from: left + from, to: right + to, amount }))
  const ends = new Map<string, End>()
  for (const { from, to } of flows) {
    ends.set(left + from, { id: left + from, name: from })
    ends.set(right + to, { id: right + to, name: to })
  }
  return { ends: [...ends.values()], ribbons }
}

/** How many names stand in each column of *flows*, and what they come to. */
function columns(tile: Tile, flows: Flow[]): { names: number; sum: number }[] {
  const { ends, ribbons } = graph(tile, flows)
  const depth = new Map(ends.map(({ id }) => [id, 0]))
  for (let moved = true; moved; ) {
    moved = false
    for (const { from, to } of ribbons)
      if (depth.get(to)! <= depth.get(from)!) {
        depth.set(to, depth.get(from)! + 1)
        moved = true
      }
  }
  const last = Math.max(0, ...depth.values())
  const found = Array.from({ length: last + 1 }, () => ({ names: 0, sum: 0 }))
  for (const { id } of ends) {
    const [out, into] = [ribbons.filter((one) => one.from === id), ribbons.filter((one) => one.to === id)].map((some) => some.reduce((sum, one) => sum + one.amount, 0)) as [number, number]
    const column = found[out === 0 ? last : depth.get(id)!]!
    column.names += 1
    column.sum += Math.max(out, into)
  }
  return found
}

/** How much of *height* the ribbons of *flows* take, so that a pixel is worth the same in *all* panels. */
function taken(tile: Tile, flows: Flow[], all: Flow[][], height: number): number {
  const apart = (names: number) => (names - 1) * APART
  const scale = Math.min(...all.flatMap((one) => columns(tile, one)).map(({ names, sum }) => (height - apart(names)) / sum))
  return Math.min(height, Math.max(...columns(tile, flows).map(({ names, sum }) => scale * sum + apart(names))))
}

/** The room around the ribbons of *flows*: at the sides for the names, and below so that a pixel is worth the same in *all* panels. */
export function roomOf(tile: Tile, flows: Flow[], all: Flow[][], width: number, height: number) {
  const side = Math.min((Math.max(...flows.flatMap(({ from, to }) => [from.length, to.length])) + 9) * LETTER, width * 0.3)
  return { top: EDGE, right: side, bottom: height - EDGE - taken(tile, flows, all, height - 2 * EDGE), left: side }
}

/** What stands beside an end: its name, cut to the *room* there is in pixels, and its amount. */
function named(name: string, value: number, room: number): string {
  const amount = ` ${brief(value)}`
  const most = Math.floor(room / LETTER) - amount.length
  return (name.length > most ? `${name.slice(0, Math.max(1, most - 1))}…` : name) + amount
}

/** The line along the middle of a ribbon, by points that are close enough to each other to find the pointer on it. */
function middle({ x1, y1, x2, y2 }: Drawn): Spot[] {
  const count = Math.max(4, Math.ceil(Math.abs(x2 - x1) / 10))
  return Array.from({ length: count + 1 }, (_, one) => one / count).map((t) => [x1 + (x2 - x1) * (1.5 * t * (1 - t) + t ** 3), y1 + (y2 - y1) * t * t * (3 - 2 * t)])
}

interface Drawing {
  tile: Tile
  /** What runs in this panel, and in each of the panels. */
  flows: Flow[]
  all: Flow[][]
  colour: (name: string) => string
  height: number
  title: string
}

export default function Sankey({ tile, flows, all, colour, height, title }: Drawing) {
  const definition = useMemo(() => {
    const { ends, ribbons } = graph(tile, flows)
    const names = [...new Set(ends.map(({ name }) => name))]
    const print = (amount: number) => `${quantity(amount)} ${tile.unit}`.trimEnd()
    const run = (one: Drawn): Drawn & Found => {
      const [from, to] = [one.sourceNode.data.name, one.targetNode.data.name]
      const rows = [{ label: tile.show === null ? tile.y! : nameOf(tile.show), value: print(one.value), color: colour(from) }]
      return { ...one, title: `${from} to ${to}`, rows, line: middle(one), wide: Math.max(1, one.width) }
    }
    const stand = (one: Box): Box & Found => {
      const sums = [['in', one.incomingLinks], ['out', one.outgoingLinks]] as const // prettier-ignore
      const rows = sums.flatMap(([label, some]) => (some.length > 0 ? [{ label, value: print(some.reduce((sum, { value }) => sum + value, 0)) }] : []))
      return { ...one, title: one.data.name, rows, line: [[one.x, one.y0], [one.x, one.y1]], wide: one.x1 - one.x0 } // prettier-ignore
    }
    return defineChart({
      marks: [
        sankeyDiagram({
          nodes: ends, links: ribbons, nodeKey: 'id', source: 'from', target: 'to', value: 'amount', nodeWidth: 10, nodePadding: APART,
          inset: ({ width, height }) => roomOf(tile, flows, all, width, height),
          marks: ({ nodes, links, chart }) => {
            const room = roomOf(tile, flows, all, chart.width, chart.height)
            return [
              link(links.toSorted((a, b) => b.width - a.width).map(run), {
                id: 'ribbons', key: 'key', x1: 'x1', y1: 'y1', x2: 'x2', y2: 'y2', curve: d3Curve(curveBumpX),
                stroke: ({ sourceNode }) => colour(sourceNode.data.name), strokeOpacity: 0.45, strokeWidth: ({ wide }) => wide, lineCap: 'butt',
              }),
              rect(nodes.map(stand), { id: 'ends', key: 'key', x1: 'x0', x2: 'x1', y1: 'y0', y2: ({ y0, y1 }) => Math.max(y0 + 1, y1), color: ({ data }) => data.name, inset: 0 }),
              text(nodes, {
                id: 'names', key: 'key', x: ({ layer, x0, x1 }) => (layer === 0 ? x0 - 6 : x1 + 6), y: 'y', anchor: ({ layer }) => (layer === 0 ? 'end' : 'start'), fontSize: FONT, fill: 'var(--ink)',
                text: ({ data, value }) => named(data.name, value, room.left),
              }),
            ] as const // prettier-ignore
          },
        }),
      ],
      color: { scale: scaleOrdinal<string, string>().domain(names).range(names.map(colour)) },
      scales: { x: null, y: null },
      guides: false,
      margin: 0,
      ...BARE,
    }) // prettier-ignore
  }, [tile, flows, all, colour])
  return <Chart definition={definition} height={height} ariaLabel={title} />
}
