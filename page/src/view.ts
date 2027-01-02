/**
 * What the explorer draws, and the rules that keep it drawable.
 *
 * A view puts each dimension of an entry, and the compared one, in one place: across, in colour, in a pattern, one panel each,
 * held at a label, or aggregated into a sum or a mean. `settled` repairs any other arrangement, so a click, a link and a drag
 * need no rule of their own. A move changes the two dimensions that trade places, and leaves every other as it is. A
 * scale with more labels than a chart has room for is drawn in steps, such as days.
 */
import type { Aggregation, Cell, Dimension, Entry, Filter, Tile } from './api'
import { finer, isPart, partsOf, stepsOf, within, type Step } from './steps'

/** A tile that says nothing yet. */
export const BLANK: Tile = {
  title: '', text: null, summary: null, view: null, show: null, mark: 'table', x: null, y: null, color: null, pattern: null, facet: null, to: null,
  at: {}, range: {}, every: {}, over: {}, duration: null, lasts: null, against: null, lines: [], axis: null, order: null, unit: '', description: '', place: { left: null, width: null, height: null },
} // prettier-ignore

/**
 * `duration` is the curve of what is sorted, `days` has the hours of a day down and the days across, and `map` has what is
 * across at its places. `flows` runs from there to the places of what has the colour, and `sankey` from name to name.
 */
export type ViewMark = 'area' | 'line' | 'duration' | 'bar' | 'cells' | 'days' | 'map' | 'flows' | 'sankey' | 'table'
type Running = 'flows' | 'sankey'
export type Channel = 'x' | 'color' | 'pattern' | 'facet'
export const CHANNELS: Channel[] = ['x', 'color', 'pattern', 'facet']

export interface View {
  show: string
  mark: ViewMark | null
  x: string | null
  color: string | null
  pattern: string | null
  facet: string | null
  /** What a duration curve sorts beside *x*, as the days beside the hours of each. */
  sorted: string[]
  at: Record<string, string>
  /** How a dimension is aggregated: all of one that is not drawn, or each step of one that is. */
  over: Record<string, Aggregation>
  /** The step a reader chose for a long scale, `1` being every label, and `.hour` the hours of all days. One that is not here has the finest that fits. */
  every: Record<string, string>
  /** The case that the others are compared with, so that the change from it is drawn. */
  against: string | null
}

/** What each dimension showed when it was last off the chart, for when it is again. */
export type Remembered = Pick<View, 'at' | 'over'>

/** The labels of each dimension that every quantity is drawn for: some of them, or those in a range. */
export interface Kept {
  keep: Record<string, string[]>
  range: Record<string, [string, string]>
}

/** What a view is of: the entry and its dimensions, the cases that are drawn, and the labels that are kept. */
export interface Scope extends Kept {
  entry: Entry
  dims: Record<string, Dimension>
  /** The compared dimension, which a chart has as one more, a case to a label. */
  compared: string
  cases: string[]
}

const TERM = 'term'
const ORDER: ViewMark[] = ['area', 'line', 'duration', 'bar', 'cells', 'days', 'map', 'flows', 'sankey', 'table']
const COLOURS = 8
/** How many labels a pattern can tell apart, as the server says of a tile. */
const PATTERNS = 5
/** The marks with a line to dash, or with an area or a bar that can have a texture. */
const PATTERNED: ViewMark[] = ['area', 'line', 'duration', 'bar']
const PANELS = 4
/** How many steps of a scale fit where, by the mark for what runs across. */
const ROOM: Record<ViewMark, number> = { area: 800, line: 800, duration: Infinity, cells: 370, days: 370, map: 370, flows: 370, sankey: 370, table: 370, bar: 60 }
const DOWN = 60
const APART = 12
/** How many numbers the server draws at most. */
const MOST = 20_000
/** Bars get too thin to read above this many. */
const BARS = 12

/** The schema of an expression over the entries, which is an entry by its text, as `evaluate.sum(p, over=day)`. */
const EVALUATE = 'evaluate.'
/** Whether *show* names an entry, as `p` and `dual.balance` do, and is no expression over them. */
const isName = (show: string) => /^\w+(\.\w+)*$/.test(show)

/** The entries of each schema, by the words of the spec. */
export const KINDS = { source: 'Parameters', primal: 'Variables', expression: 'Expressions', terms: 'Balances', dual: 'Duals' }
export const kindOf = (entry: Entry) => entry.table.split('.')[0]!
export const nameOf = (table: string) => (table.startsWith(EVALUATE) || isName(table) ? table.slice(table.indexOf('.') + 1) : table)

/** The entry that *show* names, looked up as a query looks up a name without its schema. */
export const entryOf = (entries: Entry[], show: string) =>
  [show, `primal.${show}`, `expression.${show}`, `source.${show}`].map((table) => entries.find((one) => one.table === table)).find(Boolean)

/** The expression that *show* is, or `null` where it is a name. */
export const expressionIn = (show: string | null) => (show === null || isName(show) ? null : show.startsWith(EVALUATE) ? show.slice(EVALUATE.length) : show)

/** *dims* with the terms of *entry* as one more, if it is a balance. */
export const withTerms = (dims: Record<string, Dimension>, entry: Entry | undefined): Record<string, Dimension> =>
  entry?.terms ? { ...dims, [TERM]: { name: TERM, kind: 'text', is_axis: false, description: 'What the balance adds up', labels: Object.keys(entry.terms), colors: entry.terms, counted_by: null, has_places: false } } : dims

/** Whether one number can stand for all labels of *dim*. The terms of a balance add up to nothing, and cases are alternatives. */
export const isAggregable = ({ entry, compared }: Scope, dim: string) => dim !== compared && !(entry.terms && dim === TERM)

export function labels({ compared, dims, cases, keep, range }: Scope, dim: string): string[] {
  if (dim === compared) return cases
  const every = dims[dim] ? within(dims[dim], range[dim]) : []
  const kept = keep[dim]?.length ? every.filter((one) => keep[dim]!.includes(one)) : []
  return kept.length ? kept : every
}

const isOrdered = ({ dims }: Scope, dim: string | null) => dim !== null && dim in dims && dims[dim]!.kind !== 'text'

/** Whether a label of *dim* lasts, as an hour does, or a day that stands for many: what is sorted into a duration curve. */
const lasts = (scope: Scope, dim: string | null) => dim !== null && !scope.dims[dim]?.is_axis && (isOrdered(scope, dim) || Boolean(scope.dims[dim]?.counted_by))

/** The dimensions that run across: one, or all that a duration curve sorts. */
export const across = (view: View) => [...(view.x === null ? [] : [view.x]), ...view.sorted]

/** *view* as a duration curve of all the time it has: the typical days are sorted with their hours, wherever they were. */
export function asDuration(view: View, scope: Scope): View {
  const sorted = scope.entry.dims.filter((dim) => dim !== view.x && !view.over[dim] && lasts(scope, dim))
  const kept = (dim: string | null) => (dim !== null && sorted.includes(dim) ? null : dim)
  return { ...view, mark: 'duration', sorted, color: kept(view.color), pattern: kept(view.pattern), facet: kept(view.facet) }
}

const isPeak = ({ over }: View) => Object.values(over).some((one) => one === 'max' || one === 'min')

/** The dimensions that colours and patterns tell apart at one place across. */
const beside = ({ color, pattern }: View) => [color, pattern].filter((dim) => dim !== null)

/** Whether the numbers of two labels of *dim* add up: the output of two technologies does, and two cases, prices, peaks or means of a day do not. */
const adds = (view: View, scope: Scope, dim: string) =>
  scope.entry.usual[dim]?.aggregation === 'sum' && !isPeak(view) && (view.over[dim] === 'sum' || stepping(view, scope, dim).on === null)

/** Whether there is something to stack at each place across, and all of it adds up. */
export const stacks = (view: View, scope: Scope): boolean => beside(view).length > 0 && beside(view).every((dim) => adds(view, scope, dim))

/** Whether the colours are the parts of a whole, as the slices of a pie are. A change can be below zero, and so can a term. */
const isWhole = (view: View, scope: Scope) => view.color !== null && adds(view, scope, view.color) && !view.against && !scope.entry.terms

/** The dimension of *view* that a map knows the places of: the one across, or else the first of its entry. */
const placeDim = ({ x }: View, { entry, dims }: Scope) => [x, ...entry.dims].find((dim) => dim !== null && dims[dim]?.has_places) ?? null

/** How each of *dims* is usually aggregated, but for those whose math does not say. */
const usually = ({ entry }: Scope, dims: string[]) => Object.fromEntries(dims.flatMap((dim) => (entry.usual[dim] ? [[dim, entry.usual[dim].aggregation]] : [])))

/** *view* as a *mark* of *x* and *color* alone. Of the rest, the cases or the first of *panels* get a panel a label, and the others are aggregated. */
function only(view: View, scope: Scope, mark: ViewMark, x: string | null, color: string | null, panels: (string | null)[]): View {
  const rest = [view.facet, ...beside(view), ...across(view)].filter((dim) => dim !== null && dim !== x && dim !== color) as string[]
  const facet = [scope.compared, ...panels].find((dim) => dim !== null && rest.includes(dim)) ?? null
  return { ...view, mark, x, color, pattern: null, facet, over: { ...view.over, ...usually(scope, rest.filter((dim) => dim !== facet)) } }
}

/** *view* on a map: a circle for each label that has a place, and the colours as its slices if they add up. Other ones get a panel each. */
function asMap(view: View, scope: Scope): View {
  const color = view.color === null ? null : ([view.facet, view.color].findLast((dim) => isWhole({ ...view, color: dim }, scope)) ?? null)
  return only(view, scope, 'map', placeDim(view, scope), color, [view.facet, ...beside(view)])
}

/** Whether something can run from or to the labels of *dim*: to a place, or in parts of a whole that stand beside each other. */
const isEnd = (view: View, scope: Scope, mark: Running, dim: string | null) =>
  dim !== null && (mark === 'flows' ? Boolean(scope.dims[dim]?.has_places) : !isOrdered(scope, dim) && isWhole({ ...view, color: dim }, scope))

/** The two dimensions that something can run between, in the order that the entry has them: those on the chart, before all others. */
function ends(view: View, scope: Scope, mark: Running): [string, string] | null {
  const { dims } = scope.entry
  const [one, other] = [...new Set([view.x, view.color, ...dims])].filter((dim) => isEnd(view, scope, mark, dim)) as string[]
  if (!one || !other) return null
  return dims.indexOf(one) < dims.indexOf(other) ? [one, other] : [other, one]
}

/** Whether *dim* is a scale so long that a reader looks at a part of it, or in steps. */
export const isLong = (scope: Scope, dim: string) => isOrdered(scope, dim) && scope.dims[dim]!.labels.length > DOWN

/** Whether *dim* is a time of days that have hours. */
const isDaily = (scope: Scope, dim: string | null) =>
  dim !== null && scope.dims[dim]?.kind === 'time' && !scope.dims[dim].is_axis && stepsOf('time', labels(scope, dim)).some(({ every }) => every === 'day')

/**
 * The steps a scale can be drawn in, and the one that *view* draws it in: the one chosen, or the finest there is room for.
 *
 * `whole` is whether it can be drawn label by label. Where its hours run down, it cannot, and no step is less than a day.
 */
export function stepping(view: View, scope: Scope, dim: string): { on: Step | null; of: Step[]; room: number; whole: boolean } {
  if (!isOrdered(scope, dim) || scope.dims[dim]!.is_axis || (view.mark === 'duration' && across(view).includes(dim))) return { on: null, of: [], room: MOST, whole: true }
  const some = labels(scope, dim)
  const whole = view.mark !== 'days' || view.x !== dim
  const steps = stepsOf(scope.dims[dim]!.kind, some).filter(({ every }) => whole || every !== 'hour')
  const of = [...steps, ...partsOf(steps).filter(({ every }) => whole || every !== '.hour')]
  const drawn = (one: string | null) => (one === null || one === dim ? 1 : (stepping(view, scope, one).on?.points ?? labels(scope, one).length) || 1)
  const runs = view.x === dim
  const apart = runs ? drawn(view.color) * drawn(view.pattern) * drawn(view.facet) * (whole ? 1 : 24) : 1
  const most = runs ? ROOM[view.mark ?? 'line'] / (whole ? 1 : drawn(view.facet)) : view.facet === dim ? APART : view.pattern === dim ? PATTERNS : view.mark === 'cells' || view.mark === 'table' ? DOWN : COLOURS
  const chosen = view.every[dim]
  const room = Math.floor(MOST / apart)
  if (chosen === '1') return { on: null, of, room, whole }
  const fits = (points: number) => points <= Math.min(most, room)
  const on = of.find((one) => one.every === chosen) ?? (whole && fits(some.length) ? null : (steps.find((one) => fits(one.points)) ?? steps.at(-1) ?? null))
  return { on, of, room, whole }
}

/** Whether *dim* can be on *channel* in *view*. Some charts have no pattern, and no chart has many. */
export function takes(view: View, scope: Scope, dim: string, channel: Channel): boolean {
  if (channel !== 'pattern') return true
  const off = (one: string | null) => (one === dim ? null : one)
  const { on } = stepping({ ...view, x: off(view.x), color: off(view.color), pattern: dim, facet: off(view.facet), sorted: view.sorted.filter((one) => one !== dim) }, scope, dim)
  return (view.mark === null || PATTERNED.includes(view.mark)) && (on?.points ?? labels(scope, dim).length) <= PATTERNS
}

/** The marks that say something true of *view*. */
export function marks(view: View, scope: Scope): ViewMark[] {
  const ordered = isOrdered(scope, view.x)
  const all: ViewMark[] = [
    ...(ordered && stacks(view, scope) ? (['area'] as const) : []),
    ...(ordered ? (['line'] as const) : []),
    ...(lasts(scope, view.x) ? (['duration'] as const) : []),
    'bar',
    ...(view.color ? (['cells'] as const) : []),
    ...(view.color === null && isDaily(scope, view.x) ? (['days'] as const) : []),
    ...(scope.dims[view.x ?? '']?.has_places && (view.color === null || isWhole(view, scope)) ? (['map'] as const) : []),
    ...(['flows', 'sankey'] as const).filter((mark) => [view.x, view.color].every((dim) => isEnd(view, scope, mark, dim))),
    'table',
  ]
  return view.pattern === null ? all : all.filter((mark) => PATTERNED.includes(mark))
}

const isRunning = (mark: ViewMark): mark is Running => mark === 'flows' || mark === 'sankey'

const PEAKS = 'highest and lowest values do not add up'

/** Why *mark* says nothing true of *view*, in the words of its dimensions. It is asked of a mark that `marks` leaves out. */
export function misfit(mark: ViewMark, view: View, scope: Scope): string {
  const { x, color, pattern } = view
  if (pattern !== null && !PATTERNED.includes(mark)) return `${pattern} has a pattern`
  if (mark === 'cells') return 'nothing is on its Y axis'
  if (mark === 'days') return color === null ? `${x} has no days with hours` : `${color} is on its Y axis`
  if (mark === 'map') return scope.dims[x ?? '']?.has_places ? `${color} is no part of a whole` : `${x} has no places`
  if (mark === 'duration') return `${x} is no stretch of time`
  if (isRunning(mark)) {
    if (color === null) return 'nothing is at its other end'
    const none = isEnd(view, scope, mark, x) ? color : x
    if (mark === 'flows') return `${none} has no places`
    if (view.against) return 'a change is no part of a whole'
    if (isOrdered(scope, none)) return `${none} is a scale, and no end`
    return isPeak(view) ? PEAKS : `what ${none} tells apart does not add up`
  }
  if (!isOrdered(scope, x)) return `${x} has no order`
  if (beside(view).length === 0) return 'nothing is left to stack'
  if (isPeak(view)) return PEAKS
  return `what ${beside(view).find((dim) => !adds(view, scope, dim))} tells apart does not add up`
}

/** *view* drawn as *mark*, which was asked for before, as soon as that says something true of it again. */
export function again(view: View, mark: ViewMark, scope: Scope): View {
  if (view.mark === mark) return view
  // Steps that were given up leave a highest value behind, which only settling takes away.
  const made = settled(view, scope)
  return marks(made, scope).includes(mark) ? settled({ ...made, mark }, scope) : view
}

/** The marks that a click can draw *view* as: those that say something true of it as it is, or once a pattern or colour that they have no use for is free. */
export const choices = (view: View, scope: Scope): ViewMark[] => {
  const plain = { ...view, pattern: null }
  const [now, bare, free] = [marks(view, scope), marks(plain, scope), marks({ ...plain, color: null }, scope)]
  return ORDER.filter((mark) => (PATTERNED.includes(mark) ? now : bare).includes(mark) || (mark === 'days' && free.includes(mark)) || (mark === 'map' && placeDim(view, scope)) || (isRunning(mark) && ends(view, scope, mark)))
}

/**
 * *view* drawn as *mark*, which moves what is in its way: hours run down in place of a colour, which gets a panel each.
 *
 * Where the panels are taken too, the cases have them before all else, and the other one leaves the chart.
 */
export function drawnAs(view: View, mark: ViewMark, scope: Scope, remembered: Remembered = NOTHING): View {
  if (mark === 'duration') return landed(view, asDuration(view, scope), scope, remembered)
  if (mark === 'map') return settled(asMap(view, scope), scope)
  if (isRunning(mark)) return settled(only(view, scope, mark, ...ends(view, scope, mark)!, [view.facet]), scope)
  if (mark !== 'days') return landed(view, { ...view, mark }, scope, remembered)
  const [facet, ...others] = [view.facet, ...beside(view)].filter((dim) => dim !== null).toSorted((a, b) => Number(b === scope.compared) - Number(a === scope.compared))
  const next: View = { ...view, mark, color: null, pattern: null, facet: facet ?? null, at: { ...view.at }, over: { ...view.over } }
  for (const other of others) leave(next, other, scope, remembered)
  return landed(view, next, scope, remembered)
}

/** The label to hold *dim* at when nobody has said: the last of an axis, which all the others led to, or the first. */
export const usualLabel = (scope: Scope, dim: string) => (scope.dims[dim]?.is_axis ? labels(scope, dim).at(-1) : labels(scope, dim)[0]) ?? ''

const NOTHING: Remembered = { at: {}, over: {} }

/**
 * Take *dim* off the chart of *next*, where it shows what it did when it was last off it, or else all of it in one number.
 *
 * So a technology that gives its colour away is added up, and the chart still has all of the output. An axis is held at
 * one label, because each is a solve of its own, and so is what no math says how to aggregate. What was drawn of
 * each of its steps goes with them.
 */
function leave(next: View, dim: string, scope: Scope, remembered: Remembered): void {
  delete next.at[dim]
  delete next.over[dim]
  const usual = dim in remembered.at || scope.dims[dim]?.is_axis ? undefined : scope.entry.usual[dim]?.aggregation
  const aggregation = remembered.over[dim] ?? usual
  if (aggregation && isAggregable(scope, dim)) next.over[dim] = aggregation
  else next.at[dim] = remembered.at[dim] ?? usualLabel(scope, dim)
}

/**
 * *next* settled, which was *view* until now. What gives way for it to be drawable leaves the chart as anything else does.
 *
 * A curve that is no longer one has the days that it sorted averaged, and not the first of them alone.
 */
function landed(view: View, next: View, scope: Scope, remembered: Remembered, just: string | null = null): View {
  const made = settled(next, scope, just)
  const gone = Object.keys(made.at).filter((dim) => isDrawn(view, dim) && !(dim in next.at))
  if (gone.length === 0) return made
  for (const dim of gone) leave(made, dim, scope, remembered)
  return settled(made, scope, just)
}

/** Whether *dim* names things that stand beside each other, so that a total or a mean of them all is a fair first look. */
const isMany = (scope: Scope, dim: string) => !isOrdered(scope, dim) && !scope.dims[dim]?.is_axis && !scope.dims[dim]?.counted_by

/** Whether *entry* is a price, or a ratio of others such as a price by the hour, so that nothing of it is a part of a whole. */
const isLevel = (entry: Entry) => kindOf(entry) === 'dual' || (kindOf(entry) === 'evaluate' && entry.dims.every((dim) => entry.usual[dim]?.aggregation !== 'sum'))

/**
 * *show* as it is drawn before anyone has said how: along its longest scale, a technology in colour, a panel a case.
 *
 * What is left is aggregated where its math says how, or else held at one label.
 */
export function arranged(scope: Scope): View {
  const free = new Set(scope.entry.dims)
  const take = (one: string | undefined) => (one !== undefined && free.delete(one) ? one : null)
  const size = (dim: string) => labels(scope, dim).length
  const longest = (some: string[]) => some.toSorted((a, b) => size(b) - size(a))[0]
  const text = () => [...free].filter((dim) => !isOrdered(scope, dim))
  const isComparing = scope.cases.length > 1

  const x = take(longest([...free].filter((dim) => isOrdered(scope, dim) && size(dim) > 1)) ?? longest([...free]))
  let cases = x === null ? false : isComparing
  const compare = () => (cases ? ((cases = false), scope.compared) : null)
  const colour = () => take(scope.entry.terms ? TERM : text().filter((dim) => size(dim) <= COLOURS).at(-1))
  const color = isLevel(scope.entry) ? (compare() ?? colour()) : (colour() ?? compare())
  const facet = compare() ?? take(text().filter((dim) => size(dim) > 1 && size(dim) <= PANELS).at(-1))
  const over = usually(scope, [...free].filter((dim) => isMany(scope, dim)))
  return settled({ show: scope.entry.table, mark: null, x: x ?? scope.compared, color, pattern: null, facet, sorted: [], at: {}, over, every: {}, against: null }, scope)
}

/**
 * *view* with every dimension of its entry in one place, every label one there is, and a mark that fits.
 *
 * Something has to run across. *just* is what was moved a moment ago, which is put there only where nothing else can be.
 * What can have no pattern has a panel each, if nothing else does.
 */
export function settled(view: View, scope: Scope, just: string | null = null): View {
  const { entry, compared, cases } = scope
  const isComparing = cases.length > 1
  const dims = [...entry.dims, ...(isComparing ? [compared] : [])]
  const next: View = { ...view, sorted: [], at: {}, over: {}, every: {} }
  const taken = new Set<string>()
  for (const channel of CHANNELS) {
    const dim = view[channel] ?? (channel === 'facet' ? view.pattern : null)
    next[channel] = dim !== null && dims.includes(dim) && !taken.has(dim) && takes(view, scope, dim, channel) ? dim : null
    if (next[channel] !== null) taken.add(next[channel])
  }
  if (view.mark === 'duration') next.sorted = [...new Set(view.sorted)].filter((dim) => entry.dims.includes(dim) && !taken.has(dim) && lasts(scope, dim))
  if (next.x === null) next.x = next.sorted.shift() ?? null
  for (const dim of across(next)) taken.add(dim)
  for (const dim of entry.dims) if (!taken.has(dim) && view.over[dim] && isAggregable(scope, dim)) next.over[dim] = view.over[dim]
  const held = (dim: string) => {
    const at = view.at[dim]
    next.at[dim] = at !== undefined && labels(scope, dim).includes(at) ? at : dim === compared ? cases[0]! : usualLabel(scope, dim)
  }
  if (isComparing && !taken.has(compared)) {
    if (compared in view.at) held(compared)
    else if (next.x === null && entry.dims.length === 0) next.x = compared
    else if (next.color === null && view.mark !== 'days' && view.mark !== 'map') next.color = compared
    else next.facet = compared
  }
  if (next.x === null) {
    const drawn = [next.color, next.pattern, next.facet].filter((dim) => dim !== null && dim !== compared)
    const free = [...drawn, ...entry.dims.filter((dim) => !next.over[dim] && !drawn.includes(dim))]
    const across = free.find((dim) => dim !== just) ?? (isComparing ? compared : free[0]) ?? compared
    next.x = across
    for (const one of ['color', 'pattern', 'facet'] as const) if (next[one] === across) next[one] = null
    delete next.at[across]
  }
  if (next.mark === 'duration' && !lasts(scope, next.x)) [next.mark, next.sorted] = ['line', []]
  for (const dim of entry.dims) if (!isDrawn(next, dim) && !next.over[dim]) held(dim)
  const steps = [next.color, next.pattern, next.facet, next.x].filter((dim) => dim !== null)
  for (const dim of steps) if (view.over[dim]) next.over[dim] = view.over[dim]
  const fits = marks(next, scope)
  if (next.mark === null) {
    const long = isOrdered(scope, next.x) && labels(scope, next.x!).length > BARS
    next.mark = long ? fits[0]! : 'bar'
  } else if (!fits.includes(next.mark)) next.mark = next.mark === 'days' && next.color ? 'cells' : next.mark !== 'cells' && fits.includes('line') ? 'line' : 'bar'
  for (const dim of steps) {
    if (!(dim in view.every || dim in view.over)) continue
    const { of, room, whole } = stepping(next, scope, dim)
    const points = view.every[dim] === '1' ? whole && labels(scope, dim).length : of.find(({ every }) => every === view.every[dim])?.points
    if (of.length && points && points <= room) next.every[dim] = view.every[dim]!
    if (!stepping(next, scope, dim).on) delete next.over[dim]
  }
  return next
}

/** *dim* put on a channel, held one label at a time, or added up. What was on the channel takes the place it leaves, or leaves the chart. */
export function moved(view: View, dim: string, to: Channel | 'at' | Aggregation, scope: Scope, remembered: Remembered = NOTHING): View {
  const next: View = { ...view, sorted: view.sorted.filter((one) => one !== dim), at: { ...view.at }, over: { ...view.over }, every: { ...view.every } }
  const from = CHANNELS.find((one) => view[one] === dim) ?? null
  if (from === to) return view
  delete next.at[dim]
  delete next.over[dim]
  if (from) next[from] = null
  if (isAggregation(to)) next.over[dim] = to
  else if (to === 'x' && view.mark === 'duration' && lasts(scope, dim)) next.sorted.push(dim)
  else if (to === 'at') next.at[dim] = dim === scope.compared ? scope.cases[0]! : usualLabel(scope, dim)
  else {
    const before = view[to]
    next[to] = dim
    if (from) next[from] = before
    else if (before !== null) leave(next, before, scope, remembered)
  }
  return landed(view, next, scope, remembered, dim)
}

/** *view* without *dim* on its chart. */
export function without(view: View, dim: string, scope: Scope, remembered: Remembered = NOTHING): View {
  const next: View = { ...view, sorted: view.sorted.filter((one) => one !== dim), at: { ...view.at }, over: { ...view.over } }
  for (const channel of CHANNELS) if (view[channel] === dim) next[channel] = null
  leave(next, dim, scope, remembered)
  return landed(view, next, scope, remembered, dim)
}

/** *view* with *dim* held at *label*, which takes it off the chart. */
export function held(view: View, dim: string, label: string, scope: Scope, remembered?: Remembered): View {
  const next = moved(view, dim, 'at', scope, remembered)
  return dim in next.at ? settled({ ...next, at: { ...next.at, [dim]: label } }, scope) : next
}

/** Whether *channel* has no dimension and could take one. */
export const isFree = (view: View, channel: Channel) => view[channel] === null && !(channel === 'color' && view.mark === 'days') && !(channel === 'pattern' && !PATTERNED.includes(view.mark!)) && !(channel === 'x' && view.sorted.length > 0)

/** *view* with all of *dim* aggregated and off the chart, or `null` where that makes no sense, as for cases. */
export const aggregated = (view: View, dim: string, scope: Scope, remembered: Remembered = NOTHING): View | null =>
  isAggregable(scope, dim) ? moved(view, dim, remembered.over[dim] ?? scope.entry.usual[dim]?.aggregation ?? 'mean', scope, remembered) : null

/** *scope* with *some* of the labels of *dim* alone, which are all there are where nothing else is left out. */
export function keeping(scope: Scope, dim: string, some: string[]): Scope {
  if (dim === scope.compared) return { ...scope, cases: some }
  const { [dim]: _, ...keep } = scope.keep
  const { [dim]: __, ...range } = scope.range
  const every = scope.dims[dim]!.labels.map(String).filter((one) => some.includes(one))
  return { ...scope, range, keep: every.length === scope.dims[dim]!.labels.length ? keep : { ...keep, [dim]: every } }
}

/**
 * *view* in *next*, which is its scope with other labels of *dim*. What was one label alone has several now, so it goes
 * back to *place*, where it was on the chart, if that is free. Else they are aggregated.
 */
export function several(view: View, dim: string, next: Scope, remembered: Remembered = NOTHING, place: Channel | null = null): View {
  if (!(dim in view.at)) return landed(view, view, next, remembered)
  if (place && isFree(view, place)) return moved(view, dim, place, next, remembered)
  return aggregated(view, dim, next, remembered) ?? moved(view, dim, isFree(view, 'color') ? 'color' : 'facet', next, remembered)
}

/** *view* with *some* labels of *dim* alone, and the scope that it has them in. One label alone takes *dim* off the chart. */
export function chosen(view: View, dim: string, some: string[], scope: Scope, remembered: Remembered = NOTHING, place: Channel | null = null): [View, Scope] {
  const isThere = some.length === 1 && labels(scope, dim).includes(some[0]!)
  // A case that is not ticked joins those that are, because one alone would leave none to go on to.
  const next = isThere ? scope : keeping(scope, dim, dim === scope.compared && some.length === 1 ? [...scope.cases, ...some] : some)
  return [some.length === 1 ? held(view, dim, some[0]!, next, remembered) : several(view, dim, next, remembered, place), next]
}

/** Whether *dim* is on the chart of *view*. */
export const isDrawn = (view: View, dim: string) => [...across(view), view.color, view.pattern, view.facet].includes(dim)

/** *view* with *one* and *other* in each other's place on the chart, so that no third dimension moves. */
export function traded(view: View, one: string, other: string, scope: Scope, remembered: Remembered = NOTHING): View {
  const swapped = <T extends string | null>(dim: T) => (dim === one ? other : dim === other ? one : dim) as T
  const next: View = { ...view, x: swapped(view.x), color: swapped(view.color), pattern: swapped(view.pattern), facet: swapped(view.facet), sorted: view.sorted.map(swapped), at: { ...view.at }, over: { ...view.over } }
  // What cannot be sorted stays out of a curve, as long as there is something left to sort.
  const sorted = view.mark === 'duration' ? across(next).filter((dim) => lasts(scope, dim)) : []
  if (sorted.length) [next.x, next.sorted] = [sorted[0]!, sorted.slice(1)]
  for (const dim of [one, other]) {
    if (isDrawn(next, dim) === isDrawn(view, dim)) continue
    delete next.at[dim]
    delete next.over[dim]
    if (!isDrawn(next, dim)) leave(next, dim, scope, remembered)
  }
  return landed(view, next, scope, remembered)
}

const isAggregation = (word: string): word is Aggregation => ['sum', 'mean', 'max', 'min'].includes(word)

/** *view* looked at closer, from the step that starts at *first* to all of the one that starts at *last*, in the finest steps that fit. */
export function closer(view: View, scope: Scope, dim: string, first: Cell, last: Cell): [View, Kept] {
  const { [dim]: _, ...every } = view.every
  const [from, to] = finer(first, last, stepping(view, scope, dim).on)
  return [{ ...view, every }, ranged(scope, dim, from, to)]
}

/** What is kept, with *dim* from *from* to *to*, or whole where that is all of it. */
export function ranged({ dims, keep, range }: Scope, dim: string, from: string, to: string): Kept {
  const every = within(dims[dim]!, undefined)
  const some = within(dims[dim]!, [from, to])
  const { [dim]: _, ...others } = range
  if (some.length === every.length || some.length === 0) return { keep, range: others }
  const end = (one: string, text: string) => (dims[dim]!.kind === 'time' && one.length === 10 ? text.slice(0, 10) : text)
  return { keep, range: { ...others, [dim]: [end(from, some[0]!), end(to, some.at(-1)!)] } }
}

/** *text*, a label from the address, as the number or the text the data has. */
const typed = (scope: Scope, dim: string, text: string): string | number =>
  (scope.dims[dim]?.labels.find((one) => String(one) === text) as string | number | undefined) ?? text

/** *view* as a tile, which is what the server draws and what a dashboard file holds. */
export function tileOf(view: View, scope: Scope, title = nameOf(view.show)): Tile {
  const at: Tile['at'] = {}
  for (const [dim, one] of Object.entries(view.at)) at[dim] = typed(scope, dim, one)
  if (!(scope.compared in at)) at[scope.compared] = CHANNELS.some((one) => view[one] === scope.compared) ? scope.cases : (scope.cases[0] ?? '')
  for (const [dim, some] of Object.entries(scope.keep))
    if (scope.entry.dims.includes(dim) && !(dim in at) && some.some((one) => labels(scope, dim).includes(one))) at[dim] = labels(scope, dim).map((one) => typed(scope, dim, one))
  const every: Tile['every'] = {}
  const range: Tile['range'] = {}
  const [x, color, pattern, facet] = CHANNELS.map((one) => {
    const dim = view[one]
    const step = dim === null ? null : stepping(view, scope, dim).on
    if (step && isPart(step)) return dim + step.every
    if (step) every[dim!] = Number(step.every) || step.every
    return dim
  }) as [string | null, string | null, string | null, string | null]
  for (const [dim, ends] of Object.entries(scope.range))
    if (scope.entry.dims.includes(dim) && !(dim in at)) range[dim] = scope.dims[dim]?.kind === 'number' ? [Number(ends[0]), Number(ends[1])] : ends
  const mark = view.mark === 'bar' && beside(view).length > 0 && !stacks(view, scope) ? 'grouped' : view.mark === 'flows' ? 'map' : (view.mark as Exclude<ViewMark, 'duration' | 'days' | 'flows'>)
  const [cells, days, runs] = [view.mark === 'cells', view.mark === 'days', isRunning(view.mark!)]
  const sorted = view.mark === 'duration'
  const counted = across(view).flatMap((dim) => scope.dims[dim]?.counted_by ?? [])
  return {
    ...BLANK, title, show: ['dual', 'terms'].includes(kindOf(scope.entry)) ? view.show : nameOf(view.show), mark: sorted ? 'line' : days ? 'cells' : mark, duration: sorted ? across(view) : null, lasts: sorted ? counted.join(' * ') || null : null, x: sorted ? null : x, y: cells ? color : days ? `${view.x}.hour` : null, color: cells || runs ? null : color,
    pattern, facet, to: runs ? color : null, at, range, every, over: view.over, against: view.against,
  } // prettier-ignore
}

/** The dimension that a column of a tile is of: itself, or the time that it names a part of. */
const dimOf = (column: string | null) => column?.split('.')[0] ?? null

/** A tile of a dashboard as the explorer has it: the view, and the cases and the labels it is of. */
export function viewOf(tile: Tile, filters: Filter[], compared: string): { view: View; cases: string[]; kept: Kept } {
  const days = tile.mark === 'cells' && tile.x !== null && tile.y === `${dimOf(tile.x)}.hour`
  const color = days ? null : tile.mark === 'cells' ? tile.y : (tile.to ?? tile.color)
  const every = Object.fromEntries(Object.entries(tile.every).map(([dim, one]) => [dim, String(one)]))
  for (const column of [tile.x, color, tile.pattern, tile.facet]) if (column?.includes('.')) every[dimOf(column)!] = column.slice(column.indexOf('.'))
  const view: View = {
    show: tile.show!, mark: tile.duration ? 'duration' : days ? 'days' : tile.mark === 'grouped' ? 'bar' : tile.mark === 'map' && tile.to ? 'flows' : (tile.mark as ViewMark), x: tile.duration?.[0] ?? dimOf(tile.x), color: dimOf(color),
    pattern: dimOf(tile.pattern), facet: dimOf(tile.facet), sorted: tile.duration?.slice(1) ?? [], at: {}, over: tile.over, every, against: tile.against,
  } // prettier-ignore
  const kept: Record<string, Cell[]> = Object.fromEntries(filters.map(({ column, chosen, options }) => [column, chosen.length < options.length ? chosen : []]))
  for (const [dim, some] of Object.entries(tile.at)) kept[dim] = [some].flat()
  const keep: Record<string, string[]> = {}
  for (const [dim, some] of Object.entries(kept)) {
    if (dim === compared || some.length === 0) continue
    if (some.length === 1 && !isDrawn(view, dim)) view.at[dim] = String(some[0])
    else keep[dim] = some.map(String)
  }
  const range = Object.fromEntries(Object.entries(tile.range).map(([dim, ends]) => [dim, ends.map(String) as [string, string]]))
  return { view, cases: (kept[compared] ?? []).map(String), kept: { keep, range } }
}

/** *tile* without what a filter of the dashboard decides, so that it follows the filter as the other tiles there do. */
export function followingFilters(tile: Tile, filters: { column: string; pick: 'one' | 'many' }[]): Tile {
  const at = { ...tile.at }
  const drawn = [...[tile.x, tile.y, tile.color, tile.pattern, tile.facet, tile.to].map(dimOf), ...(tile.duration ?? [])]
  for (const { column, pick } of filters)
    if (column in at && (pick === 'many' ? drawn.includes(column) : [at[column]].flat().length === 1)) delete at[column]
  return { ...tile, at }
}

/** What the address says of a view, and `paramsOf` the other way round. */
export function viewIn(params: URLSearchParams): { view: View | null; kept: Kept } {
  const group = (name: string) => [...new Set([...params.keys()].filter((key) => key.startsWith(`${name}.`)))].map((key) => [key.slice(name.length + 1), params.getAll(key)] as const)
  const range = Object.fromEntries(group('range').filter(([, ends]) => ends.length === 2)) as Kept['range']
  const kept = { keep: Object.fromEntries(group('keep')), range }
  const show = params.get('show')
  if (!show) return { view: null, kept }
  const one = (name: string) => Object.fromEntries(group(name).map(([dim, some]) => [dim, some[0]!]))
  const mark = ORDER.find((name) => name === params.get('mark'))
  const over = Object.fromEntries(Object.entries(one('over')).filter(([, one]) => isAggregation(one))) as Record<string, Aggregation>
  return { view: { show, mark: mark ?? null, x: params.get('x'), color: params.get('color'), pattern: params.get('pattern'), facet: params.get('facet'), sorted: params.getAll('sorted'), at: one('at'), over, every: one('every'), against: params.get('against') }, kept }
}

export function paramsOf(view: View | null, { keep, range }: Kept, cases: string[]): Record<string, string | string[]> {
  const under = (name: string, some: Record<string, string | string[]>) => Object.entries(some).map(([dim, one]) => [`${name}.${dim}`, one] as const)
  const channels = view ? (['show', 'mark', ...CHANNELS, 'against'] as const).flatMap((key) => (view[key] ? [[key, view[key]] as const] : [])) : []
  return Object.fromEntries([...channels, ['sorted', view?.sorted ?? []] as const, ...under('at', view?.at ?? {}), ...under('over', view?.over ?? {}), ...under('every', view?.every ?? {}), ...under('keep', keep), ...under('range', range), ['case', cases] as const])
}
