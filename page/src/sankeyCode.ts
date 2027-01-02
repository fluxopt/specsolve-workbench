/** The file of a Sankey, which has the layout and the marks of `sankey.tsx`. */
import type { Row } from './api'
import { ribboned } from './chart'
import { indented, list, literal, object, of, round } from './code'
import { coloured, inked, numbers, paneled, sized, THEME, type Asked, type Part, type Plan } from './figure'
import { roomOf } from './sankey'

const CUT = `/** What stands beside an end: its name, cut to the *room* there is in pixels, and its amount. A letter is about 6.2 pixels wide. */
function named(name: string, value: number, room: number) {
  const amount = \` \${brief(value)}\`
  const most = Math.floor(room / 6.2) - amount.length
  return (name.length > most ? \`\${name.slice(0, Math.max(1, most - 1))}…\` : name) + amount
}`

export function sankeyCode(plan: Plan, { table, labels, drawn }: Asked): Part {
  const { frame, tile, panels, value, unsorted, seen } = plan
  const [from, to, facet] = [tile.x!, tile.to!, tile.facet]
  const { panels: flows, colour } = ribboned(frame, unsorted, panels, labels, table.colors)
  const rows = panels.flatMap((panel, at) => flows[at]!.map((one): Row => ({ ...(facet !== null && { [facet]: panel }), [from]: one.from, [to]: one.to, [value]: one.amount })))
  const used = [...(facet === null ? [] : [facet]), from, to, value]
  const names = [...new Set(flows.flat().flatMap((one) => [one.from, one.to]))]
  const rooms = flows.map((some) => object(Object.fromEntries(Object.entries(roomOf(tile, some, flows, ...seen.chart)).map(([side, one]) => [side, round(one)]))))
  const isCut = [...drawn.querySelectorAll('.sankey svg text')].some((one) => one.textContent!.includes('…'))
  const end = (side: string, column: string) => (tile.show === null ? `${of(column)}` : `\`${side} \${${of(column)}}\``)
  const [some, room] = facet === null ? ['rows', 'ROOM'] : ['some', 'ROOM.get(panel)!']
  const spec = object({
    marks: list([
      `sankeyDiagram(${object({
        nodes: `[...new Map(${some}.flatMap((row) => [[${end('from', from)}, ${of(from)}], [${end('to', to)}, ${of(to)}]] as const))].map(([id, name]) => ({ id, name }))`,
        links: `${some}.map((row) => (${object({ from: end('from', from), to: end('to', to), amount: `${of(value)}` })}))`,
        nodeKey: "'id'", source: "'from'", target: "'to'", value: "'amount'", nodeWidth: '10', nodePadding: '14', inset: room,
        marks: `({ nodes, links }) => ${list([
          `link(links.toSorted((a, b) => b.width - a.width), ${object({
            key: "'key'", x1: "'x1'", y1: "'y1'", x2: "'x2'", y2: "'y2'", curve: 'd3Curve(curveBumpX)', stroke: '(one) => COLORS.get(one.sourceNode.data.name)!', strokeOpacity: '0.45', strokeWidth: '(one) => Math.max(1, one.width)', lineCap: "'butt'",
          })})`,
          "rect(nodes, { key: 'key', x1: 'x0', x2: 'x1', y1: 'y0', y2: (one) => Math.max(one.y0 + 1, one.y1), color: (one) => one.data.name, inset: 0 })",
          `text(nodes, ${object({
            key: "'key'", x: '(one) => (one.layer === 0 ? one.x0 - 6 : one.x1 + 6)', y: "'y'", anchor: "(one) => (one.layer === 0 ? 'end' : 'start')", fontSize: '11', fill: 'INK',
            text: isCut ? `(one) => named(one.data.name, one.value, ${room}.left)` : '(one) => `${one.data.name} ${brief(one.value)}`',
          })})`,
        ])} as const`,
      })})`,
    ]),
    color: '{ scale: scaleOrdinal<string, string>().domain([...COLORS.keys()]).range([...COLORS.values()]) }',
    scales: '{ x: null, y: null }', guides: 'false', margin: '0', theme: THEME,
  }) // prettier-ignore
  const about = 'Each mark and the layout take more options than they have here: https://tanstack.com/charts/v1/docs/reference/chart-spec'
  return {
    settings: [
      ...sized(plan),
      ...inked(),
      '',
      ...coloured(names.map((one) => [one, colour(one)])),
      ...paneled(plan),
      `/** The room around the ribbons: at the sides for the names, and ${facet === null ? 'above and below for half a letter' : 'below so that a pixel is worth the same in every chart'}. */`,
      `const ROOM = ${facet === null ? rooms[0]! : `new Map(${list(panels.map((panel, at) => `[${literal(panel)}, ${rooms[at]}]`))})`}`,
    ],
    charted: [
      ...(isCut ? [CUT, ''] : []),
      `/** The chart${facet === null ? '' : ' of one label'}, the widest ribbons at the bottom. ${about} */`,
      ...(facet === null
        ? [`const chart = () => defineChart(${spec})`]
        : ['const chart = (panel: (typeof PANELS)[number][0]) => {', `  const some = rows.filter((row) => ${of(facet)} === panel)`, `  return defineChart(${indented(spec)})`, '}']),
    ],
    appended: [`/** What is drawn: how much runs from where to where. */\nfunction numbers() {\n${numbers({ rows, lines: [] }, rows, used)}\n}`],
    halo: 'PAPER',
  }
}
