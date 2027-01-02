/** A tile as a file for somewhere else: its numbers as CSV, what is on screen as a picture, and the script of `script.ts`. */
import type { Cell, Table } from './api'
import { desktop } from './desktop'
import { slug } from './format'

const quoted = (cell: Cell | undefined) => {
  const text = cell === null || cell === undefined ? '' : String(cell)
  return /[",\r\n]|^\s|\s$/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}
/** The rows with every digit they have, whatever language the computer writes numbers in. */
export const csv = ({ columns, rows }: Table) => {
  const names = Object.keys(columns)
  return [names.map(quoted), ...rows.map((row) => names.map((name) => quoted(row[name])))].map((line) => `${line.join(',')}\r\n`).join('')
}

export const fileName = (title: string, kind: string) => `${slug(title) || 'tile'}.${kind}`

function offer(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  Object.assign(document.createElement('a'), { href: url, download: name }).click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

export const saveNumbers = (title: string, table: Table) => offer(new Blob(['\ufeff', csv(table)], { type: 'text/csv' }), fileName(title, 'csv'))

export const saveScript = (title: string, script: string) => offer(new Blob([script], { type: 'text/x-python' }), fileName(title, 'py'))

/** The tile as it is on screen, at twice its size, without what is only there to change it. */
export async function savePicture(title: string, tile: HTMLElement) {
  const { domToBlob } = await import('modern-screenshot')
  const filter = (node: Node) => !(node instanceof Element && node.matches('.tile header > :not(.title), .ts-chart-tooltip'))
  offer(await domToBlob(tile, { scale: 2, filter, backgroundColor: getComputedStyle(document.body).backgroundColor }), fileName(title, 'png'))
}

/** Print *part* of the page as it is on screen, on one sheet that is as large as it, and 8 px longer, since a browser that rounds would start a second. */
export function printPage(title: string, part: HTMLElement) {
  const sheet = document.createElement('style')
  sheet.textContent = `@page { size: ${part.offsetWidth + 48}px ${part.offsetHeight + 56}px; margin: 24px; } @media print { .dashboard { width: ${part.offsetWidth}px; } }`
  document.head.append(sheet)
  if (desktop) return void desktop.pdf(fileName(title, 'pdf')).finally(() => sheet.remove())
  window.addEventListener('afterprint', () => sheet.remove(), { once: true })
  window.print()
}
