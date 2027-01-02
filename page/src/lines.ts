/** The lines over a chart, which a dashboard file asks for: what the chart, its legend and its table share of them. */
import type { Cell, DrawnLine, Row, Table } from './api'

/** A line over a chart, with a number at every step it has. */
export interface Line {
  name: string
  rows: Row[]
  /** How it is dashed, which tells it from the others, as all of them are of one colour. */
  dash: string | undefined
}

const DASHES = [undefined, '7 4', '2 3']

/** The lines that have numbers, and no problem. */
const numbered = (drawn: DrawnLine[]) => drawn.filter((line) => 'rows' in line)

/** The lines over a chart with *steps* of the column *along*. One without that column is level, so it has its number at each of them. */
export function linesOver(along: string | null, steps: Cell[], drawn: DrawnLine[] = []): Line[] {
  const place = new Map(steps.map((step, at) => [step, at]))
  const at = (row: Row) => place.get(row[along!] ?? null) ?? -1
  return numbered(drawn).map(({ name, columns, rows }, nth) => {
    const finite = rows.filter((row) => typeof row.value === 'number')
    const placed =
      along === null ? finite
      : along in columns ? finite.filter((row) => place.has(row[along] ?? null)).sort((a, b) => at(a) - at(b))
      : finite.flatMap((row) => steps.map((step) => ({ ...row, [along]: step }))) // prettier-ignore
    return { name, rows: placed, dash: DASHES[nth] }
  })
}

/** *rows* and those of the lines that have the column *along*, as a line may have a number where the chart has none. */
export const withSteps = (along: string | null, rows: Row[], drawn: DrawnLine[] = []) => (along === null ? rows : rows.concat(...numbered(drawn).map((line) => (along in line.columns ? line.rows : []))))

/** Whether *row* of a line is in the panel of one label of *facet*. One that has no such column is in all of them. */
export const isIn = (row: Row, facet: string | null, panel: Cell) => facet === null || !(facet in row) || row[facet] === panel

/** The column that names the line in a file of numbers. No spec can have a dimension of that name. */
export const OVER = 'drawn over it'

/** The rows of a tile, and under them those of each line over it, by its name. */
export const withLines = ({ columns, rows, drawn_lines = [] }: Table & { drawn_lines?: DrawnLine[] }): Table =>
  drawn_lines.length === 0 ? { columns, rows } : { columns: { ...columns, [OVER]: 'text' }, rows: [...rows, ...numbered(drawn_lines).flatMap(({ name, rows }) => rows.map((row) => ({ ...row, [OVER]: name })))] }
