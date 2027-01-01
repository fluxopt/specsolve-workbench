/** Which values of a column are drawn: all of them, some, a stretch of a long scale, or one alone. */
import { useRef, useState, type ReactNode } from 'react'

import { label } from './format'
import { isPart } from './steps'
import { isLong, keeping, labels, ranged, stepping, type Scope, type View } from './view'

/** How many labels are a list that is seen at once. In a longer one a reader types to find some. */
export const SEEN = 12
/** How many rows a list has at most, so that it opens at once whatever it is of. */
const ROWS = 200

interface Choosing {
  dim: string
  /** Every label there is, whether it is drawn or not. */
  every: string[]
  scope: Scope
  view: View
  /** Draw these alone. */
  choose: (some: string[]) => void
  /** Draw what is in *scope* alone. */
  cut: (scope: Scope) => void
}

/** Which labels of *dim* are drawn, in a few words, or `null` where that is all of them. */
export function narrowed(scope: Scope, dim: string): string | null {
  const some = labels(scope, dim)
  if (dim === scope.compared || some.length === scope.dims[dim]!.labels.length) return null
  if (dim in scope.range && !(dim in scope.keep)) return `only ${scope.range[dim]!.map((one) => label(one)).join(' to ')}`
  const others = scope.dims[dim]!.labels.map(String).filter((one) => !some.includes(one))
  return some.length > 3 && others.length <= 3 ? `all but ${listed(others)}` : `only ${listed(some)}`
}
const listed = (some: string[]) => some.slice(0, 3).map((one) => label(one)).join(', ') + (some.length > 3 ? ` and ${some.length - 3} more` : '')

export function Values({ dim, every, scope, view, choose, cut }: Choosing) {
  const [open, setOpen] = useState(false)
  const opener = useRef<HTMLButtonElement>(null)
  const at = view.at[dim]
  const some = at === undefined ? labels(scope, dim) : [at]
  const all = `All ${every.length.toLocaleString('en')}`
  const isAll = some.length === every.length
  if (isLong(scope, dim))
    return (
      <>
        {at === undefined && <Range dim={dim} scope={scope} cut={cut} />}
        <One key="one" dim={dim} of={labels(scope, dim)} on={at} pick={(one) => choose([one])} />
        {!isAll && <button onClick={() => cut(keeping(scope, dim, every))}>{all}</button>}
        {at === undefined && view.x === dim && (view.mark === 'line' || view.mark === 'area') && !isPart(stepping(view, scope, dim).on) && <small className="why">Or drag over the chart to look closer.</small>}
      </>
    ) // prettier-ignore
  const part = dim === scope.compared ? listed(some) : narrowed(scope, dim)?.replace(/^only /, '')
  const said = some.length === 1 ? label(some[0]) : isAll ? all : `${some.length} of ${every.length}: ${part}`
  return (
    <>
      <button ref={opener} className="value" aria-expanded={open} aria-label={`Values of ${dim}: ${said}`} aria-current={!isAll || undefined} onClick={() => setOpen(!open)}>
        <span>{said}</span>
      </button>
      {open && <List every={every} some={some} choose={choose} done={() => (setOpen(false), opener.current?.focus())} />}
    </>
  )
}

/** A tick for each value, and a way to have one alone. There is always one that is ticked. */
function List({ every, some, choose, done }: { every: string[]; some: string[]; choose: (some: string[]) => void; done: () => void }) {
  const [find, setFind] = useState('')
  const ticked = new Set(some)
  const found = every.filter((one) => label(one).toLowerCase().includes(find.trim().toLowerCase()))
  const isFinding = found.length < every.length
  const toggle = (these: string[]) => {
    const [now, are] = [new Set(ticked), new Set(these)]
    const isOn = these.every((one) => ticked.has(one))
    for (const one of are) isOn ? now.delete(one) : now.add(one)
    if (now.size) choose(every.filter((one) => now.has(one)))
  }
  const row = (key: string, words: ReactNode, these: string[], only: string) => (
    <div key={key}>
      <label>
        <input type="checkbox" checked={these.every((one) => ticked.has(one))} disabled={these.every((one) => ticked.has(one)) && these.length === ticked.size} onChange={() => toggle(these)} />
        <span>{words}</span>
      </label>
      {only && <button aria-label={`${only}: ${typeof words === 'string' ? words : key}`} onClick={() => (choose(these), done())}>{only}</button>}
    </div>
  ) // prettier-ignore
  return (
    <div className="list">
      {every.length > SEEN && <input type="search" autoFocus aria-label="Find values" placeholder="Find values" value={find} onChange={(event) => setFind(event.target.value)} />}
      {found.length > 0 && row('all', isFinding ? `All ${found.length} found` : `All ${every.length}`, found, isFinding && found.length > 1 ? 'only these' : '')}
      <div>
        {found.slice(0, ROWS).map((one) => row(one, label(one), [one], 'only this'))}
        {found.length === 0 && <p>None is called that.</p>}
        {found.length > ROWS && <p>And {(found.length - ROWS).toLocaleString('en')} more. Type to find one.</p>}
      </div>
    </div>
  )
}

/** One label of a long scale. The browser's own list finds one among thousands by its first letters, and a phone has its own way to show it. */
const One = ({ dim, of, on, pick }: { dim: string; of: string[]; on: string | undefined; pick: (one: string) => void }) => (
  <select className={on === undefined ? undefined : 'on'} aria-label={`Only one ${dim}`} value={on ?? ''} onChange={(event) => pick(event.target.value)}>
    {on === undefined && <option value="" disabled hidden>or only one</option>}
    {of.map((one) => <option key={one} value={one}>{label(one)}</option>)}
  </select>
) // prettier-ignore

/** The part of a long scale that is looked at, by its first and its last label. */
function Range({ dim, scope, cut }: { dim: string; scope: Scope; cut: (scope: Scope) => void }) {
  const { kind, labels: all } = scope.dims[dim]!
  const text = (one: string) => (kind === 'time' ? one.slice(0, 10) : one)
  const [first, last] = [text(String(all[0])), text(String(all.at(-1)))]
  const [from, to] = (scope.range[dim] ?? [first, last]).map(text) as [string, string]
  const before = (a: string, b: string) => (kind === 'time' ? a < b : +a < +b)
  const end = (name: string, on: string, pick: (one: string) => void) => <End key={name} name={`${dim}, ${name}`} kind={kind === 'time' ? 'date' : 'number'} on={on} first={first} last={last} pick={pick} />
  const keep = (a: string, b: string) => cut({ ...scope, ...ranged(scope, dim, a, b) })
  return (
    <>
      {end('from', from, (one) => keep(one, before(to, one) ? last : to))}
      <span>to</span>
      {end('to', to, (one) => keep(before(one, from) ? first : from, one))}
    </>
  )
}

/** One end of a range. What is typed counts once it is on the scale, so that half a year is not a year. */
export function End({ name, kind, on, first, last, pick }: { name: string; kind: string; on: string; first: string; last: string; pick: (one: string) => void }) {
  const [typed, setTyped] = useState({ on, text: on })
  // The end is moved elsewhere too, as by a drag over the chart, and the field stays the same one, so that it keeps the focus.
  if (typed.on !== on) setTyped({ on, text: on })
  const take = (input: HTMLInputElement) => input.value !== on && input.value !== '' && input.validity.valid && pick(input.value)
  return (
    <input
      type={kind} aria-label={name} value={typed.text} min={first} max={last}
      onChange={(event) => (setTyped({ on, text: event.target.value }), kind === 'date' && take(event.target))}
      onBlur={(event) => take(event.target) || setTyped({ on, text: on })}
      onKeyDown={(event) => event.key === 'Enter' && take(event.currentTarget)}
    /> // prettier-ignore
  )
}
