/** A tile as a file for somewhere else: its numbers as CSV, and what is on screen as a picture. */
import type { Cell, Table } from './api'
import { desktop } from './desktop'

const quoted = (cell: Cell | undefined) => {
  const text = cell === null || cell === undefined ? '' : String(cell)
  return /[",\r\n]|^\s|\s$/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}
/** The rows with every digit they have, whatever language the computer writes numbers in. */
export const csv = ({ columns, rows }: Table) => {
  const names = Object.keys(columns)
  return [names.map(quoted), ...rows.map((row) => names.map((name) => quoted(row[name])))].map((line) => `${line.join(',')}\r\n`).join('')
}

/** What *title* is called as a file. */
const named = (title: string, kind: string) => `${title.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '') || 'tile'}.${kind}`

async function offer(blob: Blob, name: string) {
  if (desktop) {
    const path = await desktop.place(name)
    if (path !== null) await desktop.write(path, new Uint8Array(await blob.arrayBuffer()))
    return
  }
  const url = URL.createObjectURL(blob)
  Object.assign(document.createElement('a'), { href: url, download: name }).click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

export const saveNumbers = (title: string, table: Table) => offer(new Blob(['\ufeff', csv(table)], { type: 'text/csv' }), named(title, 'csv'))

/** The tile as it is on screen, at twice its size, without what is only there to change it. */
export async function savePicture(title: string, tile: HTMLElement) {
  const { domToBlob } = await import('modern-screenshot')
  const filter = (node: Node) => !(node instanceof Element && node.matches('.tile header > :not(.title), .ts-chart-tooltip'))
  await offer(await domToBlob(tile, { scale: 2, filter }), named(title, 'png'))
}

/** Print *part* of the page as it is on screen, on one sheet that is as large as it, and 8 px longer, since a browser that rounds would start a second. */
export async function printPage(title: string, part: HTMLElement) {
  const margin = 24
  const [width, height] = [part.offsetWidth + 2 * margin, part.offsetHeight + 2 * margin + 8]
  const path = await desktop?.place(named(title, 'pdf'))
  if (path === null) return
  const sheet = document.createElement('style')
  sheet.textContent = `@page { size: ${width}px ${height}px; margin: ${margin}px; } @media print { .board-page { width: ${part.offsetWidth}px; } }`
  document.head.append(sheet)
  if (desktop) return void desktop.pdf(path!, { width, height, margin }).finally(() => sheet.remove())
  window.addEventListener('afterprint', () => sheet.remove(), { once: true })
  window.print()
}
