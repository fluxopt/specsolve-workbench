/** What a file of TypeScript is written with. */
import type { Cell } from './api'

/** *css* as a light page has it, in a notation that every program reads. */
export function hex(css: string): string {
  const probe = Object.assign(document.createElement('i'), { className: 'paper' })
  probe.style.color = css
  document.body.append(probe)
  const brush = new OffscreenCanvas(1, 1).getContext('2d')!
  brush.fillStyle = getComputedStyle(probe).color
  probe.remove()
  brush.fillRect(0, 0, 1, 1)
  return `#${[...brush.getImageData(0, 0, 1, 1).data.slice(0, 3)].map((one) => one.toString(16).padStart(2, '0')).join('')}`
}

export const quoted = (text: string) => (/['\\\p{C}]/u.test(text) ? JSON.stringify(text) : `'${text}'`)
export const literal = (one: Cell) => (typeof one === 'string' ? quoted(one) : String(one))
export const isName = (text: string) => /^[a-z_$][\w$]*$/i.test(text)
/** *column* of a `row`. */
export const of = (column: string) => (isName(column) ? `row.${column}` : `row[${quoted(column)}]`)
export const indented = (text: string) => text.replaceAll('\n', '\n  ')
/** *parts* between two brackets, on a line of their own each where one line has no room for them. */
function between([open, close]: string, parts: string[], space = ' '): string {
  const line = parts.join(', ')
  if (line.length < 110 && !line.includes('\n')) return `${open}${space}${line}${space}${close}`
  return `${open}\n${parts.map((one) => `  ${indented(one)},\n`).join('')}${close}`
}
export const list = (parts: string[]) => between('[]', parts, '')
/** A list of many short things, as many in a line as there is room for. */
export function filled(parts: string[]): string {
  const lines = ['']
  for (const one of parts) {
    if (lines.at(-1)!.length + one.length > 118) lines.push('')
    lines[lines.length - 1] += `${one}, `
  }
  return lines.length === 1 ? `[${parts.join(', ')}]` : `[\n${lines.map((one) => `  ${one.trimEnd()}\n`).join('')}]`
}
/** An object of code. What is `null` is left out, and a name alone is enough for a variable of that name, or one that is spread. */
export const object = (parts: Record<string, string | null>) =>
  between('{}', Object.entries(parts).flatMap(([name, code]) => (code === null ? [] : code === name ? [name] : [`${isName(name) ? name : quoted(name)}: ${code}`]))) // prettier-ignore
export const pairs = (some: Iterable<readonly [string, string]>) => `new Map(${filled([...some].map(([one, other]) => `[${one}, ${other}]`))})`
export const round = (one: number) => String(Math.round(one * 100) / 100)
/** *text* in an SVG that is in a template of the file. */
export const inside = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replace(/[\\`]|\$(?=\{)/g, '\\$&')
