/** A tile of what runs from one name to another: a ribbon each, as wide as its number, with the names where they end. */
import { defineChart, type ChartPoint, type SceneNode } from '@tanstack/charts'
import { createMarkWithScaleValues } from '@tanstack/charts/mark/scale-values'
import { sankeyDiagram, type SankeyLink, type SankeyNode } from '@tanstack/charts/network/sankey'
import { Chart } from '@tanstack/charts/react'
import { tooltip } from '@tanstack/charts/tooltip'
import { useMemo } from 'react'

import type { Tile } from './api'
import { pointOf, type Flow, type Found, type Spot } from './flows'
import { brief, quantity } from './format'
import { nameOf } from './view'

interface End {
  id: string
  name: string
}
interface Ribbon {
  from: string
  to: string
  amount: number
}
type Box = SankeyNode<End, Ribbon, string>
type Drawn = SankeyLink<End, Ribbon, string>

/** The narrowest that names may stand above each other, in pixels, and how wide a letter is. */
const [APART, FONT, LETTER] = [14, 11, 6.2]
/** The room above and below, which half of a name needs beside a thin end. */
const EDGE = 8

/** The ends of *flows*. Of an entry, a name on the left is another than the same name on the right. */
function graph(tile: Tile, flows: Flow[]): { ends: End[]; ribbons: Ribbon[] } {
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

/** The line along the middle of a ribbon, as a path and as points close enough to each other to find the pointer on it. */
function curve({ x1, y1, x2, y2 }: Drawn): { path: string; points: Spot[]; middle: Spot } {
  const count = Math.max(4, Math.ceil(Math.abs(x2 - x1) / 10))
  const at = (t: number): Spot => [x1 + (x2 - x1) * (1.5 * t * (1 - t) + t ** 3), y1 + (y2 - y1) * t * t * (3 - 2 * t)]
  const half = (x1 + x2) / 2
  return { path: `M${x1},${y1}C${half},${y1} ${half},${y2} ${x2},${y2}`, points: Array.from({ length: count + 1 }, (_, one) => at(one / count)), middle: at(0.5) }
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
    const said = (amount: number) => `${quantity(amount)} ${tile.unit}`.trimEnd()
    const long = Math.max(...ends.map(({ name }) => name.length + 9)) * LETTER
    const beside = (width: number) => Math.min(long, width * 0.3)
    const mark = (boxes: readonly Box[], links: readonly Drawn[], width: number) =>
      createMarkWithScaleValues<Found, number, number, never, never>(({ markIndex }) => {
        const id = `flows-${markIndex}`
        const last = Math.max(...boxes.map((one) => one.layer))
        const letters = Math.floor(beside(width) / LETTER)
        return {
          id,
          channels: {},
          render: () => {
            const runs = links.toSorted((a, b) => b.width - a.width).map((one, at) => {
              const color = colour(one.sourceNode.data.name)
              const { path, points, middle } = curve(one)
              const found = { title: `${one.sourceNode.data.name} to ${one.targetNode.data.name}`, rows: [{ label: tile.show === null ? tile.y! : nameOf(tile.show), value: said(one.value), color }] }
              const point = pointOf(id, found, boxes.length + at, middle, color)
              const node: SceneNode = { kind: 'polyline', key: `${one.key}`, points, path, interaction: { point }, style: { fill: 'none', stroke: color, strokeOpacity: 0.45, strokeWidth: Math.max(1, one.width) } }
              return { node, point }
            })
            const stands = boxes.map(({ key, data, x0, x1, y0, y1, x, y, incomingLinks, outgoingLinks }, at) => {
              const sums = [['in', incomingLinks], ['out', outgoingLinks]] as const // prettier-ignore
              const rows = sums.flatMap(([label, some]) => (some.length > 0 ? [{ label, value: said(some.reduce((sum, link) => sum + link.value, 0)) }] : []))
              const point = pointOf(id, { title: data.name, rows }, at, [x, y], colour(data.name))
              const node: SceneNode = { kind: 'rect', key, x: x0, y: y0, width: x1 - x0, height: Math.max(1, y1 - y0), interaction: { point }, style: { fill: colour(data.name) } }
              return { node, point }
            })
            const names: SceneNode[] = boxes.map(({ key, data, layer, x0, x1, y, value }) => {
              const amount = ` ${brief(value)}`
              const room = letters - amount.length
              const name = data.name.length > room ? `${data.name.slice(0, Math.max(1, room - 1))}…` : data.name
              return { kind: 'label', key: `name|${key}`, x: layer === 0 ? x0 - 6 : x1 + 6, y, text: name + amount, anchor: layer === 0 ? 'end' : 'start', baseline: 'middle', fontSize: FONT, className: layer > 0 && layer < last ? 'over' : undefined, style: { fill: 'var(--ink)' } }
            })
            const drawn = [...runs, ...stands]
            return { nodes: [...drawn.map(({ node }) => node), ...names], points: [...stands, ...runs].map(({ point }) => point) }
          },
        }
      })
    return defineChart({
      marks: [
        sankeyDiagram({
          nodes: ends, links: ribbons, nodeKey: 'id', source: 'from', target: 'to', value: 'amount', nodeWidth: 10, nodePadding: APART,
          inset: ({ width, height }) => ({ top: EDGE, bottom: height - EDGE - taken(tile, flows, all, height - 2 * EDGE), left: beside(width), right: beside(width) }),
          marks: ({ nodes, links, chart }) => [mark(nodes, links, chart.width)] as const,
        }),
      ],
      scales: { x: null, y: null },
      guides: false,
      margin: 0,
      focus: 'nearest',
      tooltip: { use: tooltip, content: ([point]: readonly ChartPoint<Found, number, number>[]) => ({ title: point!.datum.title, rows: point!.datum.rows }) },
    }) // prettier-ignore
  }, [tile, flows, all, colour])
  return <Chart definition={definition} height={height} ariaLabel={title} />
}
