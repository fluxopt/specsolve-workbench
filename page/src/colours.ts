/** What a label is drawn in, as CSS, and which colours look alike. */
import * as chromatic from 'd3-scale-chromatic'

/** The colours that have a name, in the order in which they are given out, and grey. `project.py` has the same. */
export const HUES = ['blue', 'orange', 'teal', 'yellow', 'pink', 'green', 'purple', 'red', 'grey']
export const SHADES = ['light ', '', 'dark ']
/** What labels are drawn in by themselves, in the order that they take them, as `COLORS` of `project.py` has them. */
const COLORS = ['', 'dark ', 'light '].flatMap((shade) => HUES.slice(0, 8).map((hue) => shade + hue))
/** The scales that a column can have, by what is the same of them, in the order of `project.py`. */
export const SCALES = {
  'Light to dark': ['blues', 'greens', 'greys', 'oranges', 'purples', 'reds', 'bugn', 'bupu', 'gnbu', 'orrd', 'pubu', 'pubugn', 'purd', 'rdpu', 'ylgn', 'ylgnbu', 'ylorbr', 'ylorrd'],
  'Through several colours': ['viridis', 'cividis', 'magma', 'inferno', 'plasma', 'turbo', 'cubehelix', 'warm', 'cool'],
  'Out from the middle': ['brbg', 'prgn', 'piyg', 'puor', 'rdbu', 'rdgy', 'rdylbu', 'rdylgn', 'spectral'],
  'Round, for hours or months': ['rainbow', 'sinebow'],
  'A few colours': ['accent', 'category10', 'dark2', 'observable10', 'paired', 'pastel1', 'pastel2', 'set1', 'set2', 'set3', 'tableau10'],
}
export type Kind = keyof typeof SCALES
/** What each pair of letters is short for in a name such as `ylgnbu`. */
const SHORT: Record<string, string> = { bg: 'blue-green', br: 'brown', bu: 'blue', gn: 'green', gy: 'grey', or: 'orange', pi: 'pink', pr: 'purple', pu: 'purple', rd: 'red', yg: 'yellow-green', yl: 'yellow' }
/** The words that a *scale* is found by, which are its name and the colours that are short in it. */
export function wordsOf(scale: string): string {
  const pairs = scale.match(/../g)!
  return pairs.join('') === scale && pairs.every((one) => one in SHORT) ? [scale, ...pairs.map((one) => SHORT[one])].join(' ') : scale
}

/** The part of a scale that can be seen on a light page, and the one on a dark page, which starts at the end that is near to that. */
const PARTS: Partial<Record<Kind, [light: [number, number], dark: [number, number]]>> = {
  'Light to dark': [[0.3, 1], [0.8, 0.08]],
  'Through several colours': [[0, 0.9], [0.18, 1]],
  'Out from the middle': [[0.1, 0.9], [0.1, 0.9]],
}

const steps = new Map<string, (at: number) => string>()
const sets = new Map<string, readonly string[]>()
for (const [name, one] of Object.entries(chromatic)) {
  if (typeof one === 'function') steps.set(name.replace(/^interpolate|Default$/g, '').toLowerCase(), one)
  else if (typeof one[0] === 'string') sets.set(name.replace('scheme', '').toLowerCase(), one as readonly string[])
}

/** A colour as `colors.yaml` has it, or a step of a scale such as `blues 0/4`, as CSS for a light and for a dark page. A label without one is grey. */
export function paint(color: string | null | undefined): string {
  if (!color) return 'var(--dim)'
  if (color.startsWith('#')) return `light-dark(${color}, oklch(from ${color} max(l, 0.6) c h))`
  const [, scale, at, of] = /^(\w+) (\d+)\/(\d+)$/.exec(color) ?? []
  if (scale) return step(scale, Number(at), Number(of))
  const [shade, hue] = color.split(' ') as [string, string?]
  if (!hue) return `var(--${color})`
  return shade === 'light' ? mixed(`var(--${hue})`, 50, '#fff') : `light-dark(${darker(`var(--${hue})`).join(', ')})`
}

const mixed = (color: string, share: number, other: string) => `color-mix(in oklab, ${color} ${share}%, ${other})`
/** The dark shade of *color* on a light page and on a dark one. */
const darker = (color: string) => [mixed(color, 60, '#000'), mixed(color, 68, '#000')] as const

/** Step *at* of the *of* that a scale has. One of a few colours has them at the first places, and then their dark shades. */
function step(scale: string, at: number, of: number): string {
  const set = sets.get(scale)
  if (set) return set[at] ? seen(set[at], set[at]) : set[at - set.length] ? seen(...darker(set[at - set.length]!)) : paint(null)
  const kind = (Object.keys(SCALES) as Kind[]).find((one) => SCALES[one].includes(scale))!
  if (kind.startsWith('Round')) return seen(steps.get(scale)!(at / of), steps.get(scale)!(at / of))
  const parts = PARTS[kind]
  const inwards = kind === 'Light to dark' || kind === 'Through several colours' ? Math.max(0, 0.2 - 0.05 * (of - 2)) : 0
  const far = of < 2 ? 0.5 : inwards + ((1 - 2 * inwards) * at) / (of - 1)
  const on = ([from, to]: [number, number]) => steps.get(scale)!(from + (to - from) * far)
  return seen(on(parts?.[0] ?? [0, 1]), on(parts?.[1] ?? [0, 1]))
}

/** The colours that a *scale* has for *of* labels. */
export const sample = (scale: string, of: number) =>
  scale === 'distinct' ? COLORS.slice(0, of).map(paint) : Array.from({ length: of }, (_, at) => paint(`${scale} ${at}/${of}`))

/** One colour on a light page and another on a dark one, neither as light or as dark as that is. */
const seen = (light: string, dark: string) => `light-dark(oklch(from ${light} min(l, 0.88) c h), oklch(from ${dark} max(l, 0.43) c h))`

/** What no cone for red, and none for green, makes of red, green and blue light (Machado, Oliveira and Fernandes, 2009). */
const BLIND = [
  [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
  [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
] as const

type Light = [red: number, green: number, blue: number]
const times = (rows: readonly (readonly number[])[], light: Light) => rows.map((row) => row.reduce((sum, one, at) => sum + one * light[at]!, 0)) as Light

/** What *color* is on the page as it is now, as red, green and blue up to 255. */
function pixelOf(color: string | null | undefined): number[] {
  const probe = document.body.appendChild(document.createElement('i'))
  probe.style.color = paint(color)
  const dot = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d')!
  dot.fillStyle = getComputedStyle(probe).color
  probe.remove()
  dot.fillRect(0, 0, 1, 1)
  return [...dot.getImageData(0, 0, 1, 1).data].slice(0, 3)
}

/** The same as a code such as `#7a5230`. */
export const hexOf = (color: string | null | undefined) => `#${pixelOf(color).map((one) => one.toString(16).padStart(2, '0')).join('')}`

const lightOf = (color: string) => pixelOf(color).map((one) => (one / 255 <= 0.04045 ? one / 255 / 12.92 : ((one / 255 + 0.055) / 1.055) ** 2.4)) as Light

/** How far apart two colours look, of which black and white are 100 (in OKLab). */
function apart(one: Light, other: Light): number {
  const look = (light: Light) => {
    const cones = times([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]], light).map(Math.cbrt) as Light
    return times([[0.2104542553, 0.793617785, -0.0040720468], [1.9779984951, -2.428592205, 0.4505937099], [0.0259040371, 0.7827717662, -0.808675766]], cones)
  }
  const there = look(other)
  return 100 * Math.hypot(...look(one).map((value, at) => value - there[at]!))
}

/** To whom two colours look alike on the page as it is now: to everybody, to some who are colour-blind, or to nobody. */
export function alike(one: string, other: string): 'all' | 'some' | null {
  const [here, there] = [lightOf(one), lightOf(other)]
  const blind = (light: Light, rows: (typeof BLIND)[number]) => times(rows, light).map((value) => Math.min(1, Math.max(0, value))) as Light
  if (apart(here, there) < 10) return 'all'
  return BLIND.some((rows) => apart(blind(here, rows), blind(there, rows)) < 6) ? 'some' : null
}
