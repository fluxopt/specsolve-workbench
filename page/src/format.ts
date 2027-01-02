import type { Cell, DrawnTile, Kind, Row } from './api'

const compactFormat = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1, signDisplay: 'negative' })
const fixed = [0, 1, 2, 3, 4].map(
  (digits) => new Intl.NumberFormat('en', { minimumFractionDigits: digits, maximumFractionDigits: digits, signDisplay: 'negative' }),
)

const plain = new Intl.NumberFormat('en', { maximumFractionDigits: 3, signDisplay: 'negative' })

/** A tick of an axis: in full under 10,000, and compact above. */
export const tick = (value: number) => (Math.abs(value) < 10_000 ? plain : compactFormat).format(value)

const rough = new Intl.NumberFormat('en', { maximumSignificantDigits: 4, signDisplay: 'negative' })

/** A number written in a chart, where there is room for few digits. */
export const brief = (value: number) => (Math.abs(value) < 10_000 ? rough : compactFormat).format(value)

/** A key figure, and how far another is from it. */
export const short = (value: number) => (Math.abs(value) >= 10_000 ? compactFormat.format(value) : quantity(value))
export const change = (from: number, to: number) => {
  if (from === 0 || from === to) return ''
  const by = Math.abs((to / from - 1) * 100)
  return by < 0.05 ? '±0%' : `${to > from ? '+' : '−'}${by.toFixed(1)}%`
}

/** As many decimals as tell apart values of this size. */
const digits = (size: number) => (size >= 1000 ? 0 : size >= 10 ? 2 : size >= 1 ? 3 : 4)

/** What a solver leaves instead of a zero. */
const isNoise = (value: number) => Math.abs(value) < 1e-9

/** A unit as a reader sees it. That of a count or a ratio, which is 1, is no word. */
export const inUnit = (unit: string | null | undefined) => (unit && unit !== '1' ? unit : '')

/** *tile* in the unit that it names, or else in the one that the spec gives it. */
export const withUnit = (tile: DrawnTile): DrawnTile => ('problem' in tile ? tile : { ...tile, unit: tile.unit || inUnit(tile.derived_unit) })

export const quantity = (value: number) =>
  fixed[Number.isInteger(value) || isNoise(value) ? 0 : digits(Math.abs(value))]!.format(value)

const month = new Intl.DateTimeFormat('en', { month: 'short', year: 'numeric', timeZone: 'UTC' })

/** A label as a reader writes it: a year without a comma, midnight as a date alone, and the first label of a step as the step. */
export function label(cell: Cell | Date | undefined, every?: string | number): string {
  if (cell === null || cell === undefined) return '–'
  const text = cell instanceof Date ? cell.toISOString() : String(cell)
  if (every === '.hour') return `${text.padStart(2, '0')}:00`
  if (typeof every === 'number') return `${text}–${Number(text) + every - 1}`
  if (every === 'week') return `week of ${text.slice(0, 10)}`
  if (every === 'month') return month.format(new Date(`${text.slice(0, 10)}T00:00Z`))
  if (every === 'quarter') return `Q${Math.ceil(Number(text.slice(5, 7)) / 3)} ${text.slice(0, 4)}`
  if (every === 'year') return text.slice(0, 4)
  const time = /^(\d{4}-\d\d-\d\d)T(\d\d:\d\d)/.exec(text)
  return time ? (time[2] === '00:00' ? time[1]! : `${time[1]} ${time[2]}`) : text
}

/** How to print each cell of a column: whole numbers as labels, others to the same decimals. */
export function printer(rows: Row[], column: string, kind: Kind): (cell: Cell) => string {
  const numbers = rows.map((row) => row[column]).filter((cell) => typeof cell === 'number')
  if (kind !== 'number' || numbers.every(Number.isInteger)) return label
  const format = fixed[digits(Math.max(...numbers.map(Math.abs)))]!
  return (cell) => (typeof cell === 'number' ? format.format(cell) : label(cell))
}

export function took(from: string, to: string | null): string {
  const time = Math.max(0, ((to === null ? Date.now() : Date.parse(to)) - Date.parse(from)) / 1000)
  return time < 60 ? `${time.toFixed(0)} s` : `${Math.floor(time / 60)} min ${(time % 60).toFixed(0)} s`
}

export const when = (at: string) => new Date(at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })

export const plural = (count: number, what: string) => `${count.toLocaleString('en')} ${what}${count === 1 ? '' : 's'}`

/** *title* as the name of a file. */
export const slug = (title: string) => title.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '')
