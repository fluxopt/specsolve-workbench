/** The columns of an entry beside each other, each with what it is on the chart, or with what it shows while it is off it. */
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react'

import type { Aggregation } from './api'
import { label } from './format'
import { Menu } from './parts'
import { isPart, PARTS } from './steps'
import { narrowed, Values } from './Values'
import { across, again, CHANNELS, chosen, drawnAs, held, isDrawn, isFree, isLong, keeping, kindOf, labels, marks, misfit, moved, several, stepping, aggregated, takes, traded, settled, usualLabel, without, type Channel, type ViewMark, type Remembered, type Scope, type View } from './view'
import { useWorkspace } from './workspace'

export const MARKS: Record<ViewMark, string> = { area: 'Area', line: 'Line', duration: 'Duration curve', bar: 'Bars', cells: 'Heat map', days: 'Hour by day', map: 'Map', flows: 'Flows', sankey: 'Sankey', table: 'Table' }
const FEATURES: Record<Channel, string> = { x: 'X axis', color: 'Colour', pattern: 'Pattern', facet: 'Panels' }
/** What a channel is called where it is not what its name says. */
const OTHERS: Partial<Record<ViewMark, Partial<Record<Channel, string>>>> = {
  cells: { color: 'Y axis' }, days: { color: 'Y axis' }, duration: { x: 'Sorted' }, map: { x: 'Place', color: 'Slices' }, flows: { x: 'From', color: 'To' }, sankey: { x: 'From', color: 'To' }, table: { x: 'Across', color: 'Down' },
} // prettier-ignore
const AGGREGATIONS: [Aggregation, string][] = [['sum', 'Sum'], ['mean', 'Average'], ['max', 'Highest'], ['min', 'Lowest']]
const AGGREGATION_WORDS = Object.fromEntries(AGGREGATIONS) as Record<Aggregation, string>
const PERIODS: Record<string, string> = { hour: 'hourly', day: 'daily', week: 'weekly', month: 'monthly', quarter: 'quarterly', year: 'yearly' }

const feature = (view: View, channel: Channel) => OTHERS[view.mark!]?.[channel] ?? FEATURES[channel]
const channelOf = (view: View, dim: string): Channel | null => (across(view).includes(dim) ? 'x' : (CHANNELS.find((one) => view[one] === dim) ?? null))
/** Whether *dim* alone runs across, where there always has to be one. */
const isAlone = (view: View, dim: string) => across(view).join() === dim

/** What is drawn of a scale that has more labels than fit, as `daily average`, or how many labels there are. */
function stepped(view: View, scope: Scope, dim: string): string | null {
  const { on, of } = stepping(view, scope, dim)
  if (of.length === 0 || !(isLong(scope, dim) || on)) return null
  if (!on) return `all ${labels(scope, dim).length.toLocaleString('en')}`
  const aggregation = AGGREGATION_WORDS[view.over[dim] ?? 'mean'].toLowerCase()
  if (isPart(on)) return `${aggregation} by ${on.every.slice(1)}`
  return on.every in PERIODS ? `${PERIODS[on.every]} ${aggregation}` : `${aggregation} of ${on.every} ${dim}s`
}

/** What *dim* shows while it is off the chart. */
function shows(view: View, scope: Scope, dim: string): string {
  const some = labels(scope, dim)
  if (!view.over[dim] || some.length === 1) return label(view.at[dim] ?? some[0])
  return `${AGGREGATION_WORDS[view.over[dim]].toLowerCase()} of ${some.length < scope.dims[dim]!.labels.length ? some.length.toLocaleString('en') : 'all'}`
}

/** All that *dim* is in *view*, in a few words. */
function wordsOf(view: View, scope: Scope, dim: string): string {
  const channel = channelOf(view, dim)
  return channel ? [feature(view, channel), stepped(view, scope, dim)].filter(Boolean).join(', ') : shows(view, scope, dim)
}

const columnsOf = (view: View, { entry, compared, cases }: Scope) => [...entry.dims, ...(cases.length > 1 || isDrawn(view, compared) ? [compared] : [])]

/**
 * The moves a reader makes, over what was there before: a column that comes off the chart shows what it did when it was
 * last off it, and the chart that was asked for is drawn again as soon as it can be.
 */
export function useMoves(scope: Scope, view: View) {
  const { setView } = useWorkspace()
  const before = useRef<Remembered & { show: string; /** Where each column was when it was last on the chart. */ place: Record<string, Channel | null> }>({ show: '', at: {}, over: {}, place: {} })
  useEffect(() => {
    if (before.current.show !== view.show) Object.assign(before.current, { show: view.show, at: {}, over: {}, place: {} })
    const { at, over, place } = before.current
    for (const dim of columnsOf(view, scope)) {
      if (isDrawn(view, dim)) {
        place[dim] = channelOf(view, dim)
        continue
      }
      delete at[dim]
      delete over[dim]
      if (view.over[dim]) over[dim] = view.over[dim]
      else if (view.at[dim] !== undefined) at[dim] = view.at[dim]
    }
  })
  /** The chart that was asked for, and the one it became. If there is another now, it did not come from here. */
  const asked = useRef<{ show: string; mark: ViewMark; became: ViewMark } | null>(null)
  const isOurs = asked.current?.show === view.show && asked.current.became === view.mark && !marks(view, scope).includes(asked.current.mark)
  const wanted = isOurs ? asked.current!.mark : view.mark!
  const go = (next: View, mark: ViewMark, of = scope) => {
    asked.current = { show: next.show, mark, became: next.mark! }
    setView(next, of)
  }
  return {
    remembered: before.current,
    wanted,
    /** Why the chart that was asked for is not the one there is. */
    misfit: wanted === view.mark ? null : `${MARKS[wanted]} does not fit: ${misfit(wanted, view, scope)}.`,
    /** Draw *next*, of the labels that *of* has, which are those there are now where nothing is said. */
    turn: (next: View, of = scope) => go(again(settled(next, of), wanted, of), wanted, of),
    draw: (mark: ViewMark) => go(drawnAs(view, mark, scope, before.current), mark),
  }
}
type Moves = ReturnType<typeof useMoves>

/** Where a pull starts or ends: at a column, or at a feature that no column has. */
type Spot = { dim: string } | { channel: Channel }
const spotOf = ({ dim, channel }: DOMStringMap): Spot => (dim ? { dim } : { channel: channel as Channel })

/** *view* once what is at *from* was pulled to *to*, or `null` where that comes to nothing. */
function pulled(view: View, scope: Scope, remembered: Remembered, from: Spot, to: Spot): View | null {
  if ('dim' in from && 'dim' in to) {
    const next = traded(view, from.dim, to.dim, scope, remembered)
    if (view.pattern !== null && next.pattern === null) return null
    return [from.dim, to.dim].every((dim) => wordsOf(next, scope, dim) !== wordsOf(view, scope, dim)) ? next : null
  }
  if ('channel' in from && 'channel' in to) return null
  const [dim, channel] = 'dim' in from ? [from.dim, (to as { channel: Channel }).channel] : [(to as { dim: string }).dim, from.channel]
  return isAlone(view, dim) || !takes(view, scope, dim, channel) ? null : moved(view, dim, channel, scope, remembered)
}

interface Pull {
  from: Spot
  /** What is under the pointer: the feature, or the column where it has none. */
  channel: Channel | null
  over: Spot | null
  at: [number, number]
}

/**
 * A card a column. A feature is pulled from one card to another, by its handle or with the card, and the cards show what
 * comes of it before it is let go. The menu of a card does the same without a pull.
 */
export function Columns({ scope, view: now, moves }: { scope: Scope; view: View; moves: Moves }) {
  const { remembered, turn, wanted } = moves
  const [pull, setPull] = useState<Pull | null>(null)
  const start = useRef<{ from: Spot; channel: Channel | null; x: number; y: number; boxes: { spot: Spot; box: DOMRect }[] } | null>(null)
  const { from, over } = pull ?? {}
  const made = (from: Spot, to: Spot) => {
    const one = pulled(now, scope, remembered, from, to)
    return one && again(one, wanted, scope)
  }
  const next = useMemo(() => (from && over ? made(from, over) : null), [now, scope, remembered, from, over, wanted])
  const view = next ?? now
  const isPulled = pull !== null
  const open = useMemo(() => new Set(from ? columnsOf(now, scope).filter((dim) => pulled(now, scope, remembered, from, { dim })) : []), [now, scope, remembered, from])
  const stop = () => {
    start.current = null
    setPull(null)
  }
  useEffect(() => {
    if (!isPulled) return
    const cancel = (event: KeyboardEvent) => event.key === 'Escape' && stop()
    document.addEventListener('keydown', cancel)
    return () => document.removeEventListener('keydown', cancel)
  }, [isPulled])

  const press = (event: PointerEvent<HTMLDivElement>) => {
    const target = event.target as Element
    const spot = target.closest<HTMLElement>('[data-dim], [data-channel]')
    // A finger on a card scrolls the page, and one on a feature pulls it.
    if (event.button !== 0 || !spot || target.closest('.pop, .off, .beside') || (event.pointerType !== 'mouse' && !target.closest('.feature'))) return
    const from = spotOf(spot.dataset)
    const channel = 'dim' in from ? channelOf(now, from.dim) : from.channel
    const boxes = [...event.currentTarget.querySelectorAll<HTMLElement>('[data-dim], [data-channel]')].map((one) => ({ spot: spotOf(one.dataset), box: one.getBoundingClientRect() }))
    start.current = { from, channel, x: event.clientX, y: event.clientY, boxes }
  }
  const under = ({ clientX: x, clientY: y }: PointerEvent) =>
    start.current?.boxes.find(({ box }) => x >= box.left && x <= box.right && y >= box.top && y <= box.bottom)?.spot ?? null
  const move = (event: PointerEvent<HTMLDivElement>) => {
    if (!start.current) return
    // It was let go where the columns do not hear of it.
    if (!event.buttons) return stop()
    const { from, channel, x, y } = start.current
    const at: Pull['at'] = [event.clientX, event.clientY]
    if (!pull && Math.hypot(at[0] - x, at[1] - y) < 5) return
    if (!pull) event.currentTarget.setPointerCapture(event.pointerId)
    setPull({ from, channel, over: under(event), at })
  }
  const drop = (event: PointerEvent<HTMLDivElement>) => {
    // Not `next`: a quick finger is gone before the last of its way is drawn.
    const to = under(event)
    const one = start.current && to && made(start.current.from, to)
    if (one) turn(one)
    stop()
  }

  const dims = columnsOf(now, scope)
  const unused = (of: View) => CHANNELS.filter((one) => isFree(of, one))
  // Where a feature finds a column its place stays, so that nothing moves under the pointer.
  const free = [...unused(view), ...Array<null>(Math.max(0, unused(now).length - unused(view).length)).fill(null)]
  return (
    <div className={isPulled ? 'columns pulling' : 'columns'} role="group" aria-label="Columns" onPointerDown={press} onPointerMove={move} onPointerUp={drop} onPointerCancel={stop}>
      {dims.map((dim) => (
        <Card key={`${now.show} ${dim}`} dim={dim} scope={scope} view={view} moves={moves} isNext={next !== null && wordsOf(next, scope, dim) !== wordsOf(now, scope, dim)} isPulled={isPulled} isOpen={open.has(dim)} />
      ))}
      {free.map((channel, at) =>
        channel === null ? <div key={at} className="unused" /> : <Unused key={channel} channel={channel} dims={dims} scope={scope} view={view} moves={moves} />,
      )}
      {pull && (
        <span className={`${pull.channel ? 'feature' : 'column'} ghost`} aria-hidden="true" style={{ translate: `${pull.at[0] + 10}px ${pull.at[1] + 8}px` }}>
          {pull.channel ? <><Icon of={feature(now, pull.channel)} />{feature(now, pull.channel)}</> : 'dim' in pull.from && <code>{pull.from.dim}</code>}
        </span>
      )}
    </div>
  ) // prettier-ignore
}

interface Shown {
  dim: string
  scope: Scope
  view: View
  moves: Moves
  /** Whether it is about to become this. */
  isNext: boolean
  isPulled: boolean
  /** Whether what is pulled can be let go here. */
  isOpen: boolean
}

function Card({ dim, scope, view, moves, isNext, isPulled, isOpen }: Shown) {
  const { turn, remembered } = moves
  const channel = channelOf(view, dim)
  const text = wordsOf(view, scope, dim)
  const now = useRef<HTMLDivElement>(null)
  const was = useRef(text)
  useLayoutEffect(() => {
    // What a pull does is seen before it is done. What anything else does to a column is pointed out.
    if (was.current !== text && !isPulled) now.current?.animate([{ backgroundColor: 'var(--flash)' }, {}], { duration: 1200, easing: 'ease-out' })
    was.current = text
  }, [text, isPulled])
  const steps = channel && stepped(view, scope, dim)
  const all = labels(scope, dim)
  const at = channel || view.over[dim] ? -1 : all.indexOf(view.at[dim]!)
  const beside = (to: number, name: string, sign: string) => (
    <button aria-label={`${name} ${dim}`} title={`${name} ${dim}`} disabled={all[to] === undefined} onClick={() => turn(held(view, dim, all[to]!, scope))}>
      {sign}
    </button>
  )
  const part = dim in view.at ? null : narrowed(scope, dim)
  return (
    <div className={['column', channel && 'drawn', isNext && 'next', isOpen && 'open'].filter(Boolean).join(' ')} data-dim={dim} role="group" aria-label={`Column ${dim}`} ref={now}>
      <div>
        <code title={scope.dims[dim]?.description}>{dim}</code>
        {steps && <small>{steps}</small>}
      </div>
      <div>
        <Menu
          button={channel ? <><Grip /><Icon of={feature(view, channel)} />{feature(view, channel)}</> : shows(view, scope, dim)}
          className={channel ? 'feature' : 'value'}
          name={`${dim}: ${text}`}
          title={channel ? 'Drag it to another column, or click' : undefined}
          on={now}
        >
          {() => <Ways dim={dim} scope={scope} view={view} moves={moves} />}
        </Menu>
        {view.mark === 'days' && view.x === dim && (
          <span className="feature" title="The hour of the day">
            <Icon of="Y axis" />Y axis
          </span>
        )}
        {channel && !isAlone(view, dim) && (
          <button className="off" aria-label={`Take ${dim} off the chart`} title={`Take ${dim} off the chart`} onClick={() => turn(without(view, dim, scope, remembered))}>
            ×
          </button>
        )}
        {at >= 0 && all.length > 1 && (
          <span className="beside">
            {beside(at - 1, 'Previous', '‹')}
            {beside(at + 1, 'Next', '›')}
          </span>
        )}
      </div>
      {part && (
        <div className="part">
          <small title={part}>{part}</small>
          <button className="off" aria-label={`Show all of ${dim}`} title={`Show all of ${dim}`} onClick={() => turn(view, keeping(scope, dim, scope.dims[dim]!.labels.map(String)))}>
            ×
          </button>
        </div>
      )}
    </div>
  ) // prettier-ignore
}

/** What a move does to the other columns, in the words of their cards. */
const changesIn = (view: View, next: View, dim: string, scope: Scope) =>
  columnsOf(view, scope).filter((other) => other !== dim && wordsOf(next, scope, other) !== wordsOf(view, scope, other)).map((other) => `${other}: ${wordsOf(next, scope, other)}`).join(', ') // prettier-ignore

/**
 * All that can be decided about a column: which of its values, what shows them, and how they are aggregated. A row is
 * there only where it has something to decide, so one value alone has none but the first.
 */
function Ways({ dim, scope, view, moves }: { dim: string; scope: Scope; view: View; moves: Moves }) {
  const { turn, remembered, wanted } = moves
  const { allCases } = useWorkspace()
  const channel = channelOf(view, dim)
  const some = labels(scope, dim)
  const every = dim === scope.compared ? allCases.filter((one) => one.answered && one.name !== view.against).map((one) => one.name) : scope.dims[dim]!.labels.map(String)
  const isOne = channel === null && (dim in view.at || some.length === 1)
  const off = aggregated(view, dim, scope, remembered)
  const other = (next: View) => changesIn(view, again(next, wanted, scope), dim, scope)
  const heir = isAlone(view, dim) ? (off ?? held(view, dim, usualLabel(scope, dim), scope, remembered)).x : dim
  return (
    <div className="ways">
      <Way title="Values" name={`Which ${dim}`}>
        <Values
          dim={dim} every={every} scope={scope} view={view}
          choose={(some) => turn(...chosen(view, dim, some, scope, remembered, remembered.place[dim]))}
          cut={(next) => turn(several(view, dim, next, remembered, remembered.place[dim]), next)}
        />
      </Way>
      {!isOne && (
        <Way title="As" name={`${dim} as`} note={off ? undefined : `${dim === scope.compared ? 'Cases' : 'Terms'} are never aggregated. Choose one alone to take them off the chart.`}>
          {CHANNELS.filter((one) => takes(view, scope, dim, one)).map((one) => {
            const next = channel === one ? view : moved(view, dim, one, scope, remembered)
            return <Option key={one} words={feature(view, one)} on={channel === one} pick={() => turn(next)} small={channel === one ? '' : other(next)} icon />
          })}
          {off && <Option words="Not on the chart" on={channel === null} pick={() => channel && turn(off)} small={channel ? other(off) : ''} />}
        </Way>
      )}
      {!isOne && (channel === null || stepped(view, scope, dim)) && <Aggregate dim={dim} scope={scope} view={view} moves={moves} />}
      {heir !== dim && (
        <p>
          Something has to run across. If {dim} leaves the chart, {heir} takes its place.
        </p>
      )}
    </div>
  ) // prettier-ignore
}

/** How the values of a column become one number, or on the chart one for each of its steps. */
function Aggregate({ dim, scope, view, moves: { turn, remembered } }: { dim: string; scope: Scope; view: View; moves: Moves }) {
  const channel = channelOf(view, dim)
  const usual = scope.entry.usual[dim]
  const { on, of, room, whole } = stepping(view, scope, dim)
  const aggregation = view.over[dim] ?? 'mean'
  const isPut = channel === null || on !== null
  // The page under the chart warns of it too, once it is drawn. A price is what the server leaves out of that.
  const isOdd = isPut && aggregation === 'sum' && usual?.aggregation === 'mean' && kindOf(scope.entry) !== 'dual'
  const note = isOdd ? `A sum is unusual here: ${usual.why}, so an average is usually meant.` : channel === null && usual?.why ? `${AGGREGATION_WORDS[usual.aggregation]} is usual: ${usual.why}.` : undefined
  return (
    <Way title="Aggregate" name={`Aggregate ${dim}`} note={note} isOdd={isOdd}>
      {isPut &&
        AGGREGATIONS.map(([one, words]) => (
          <Option
            key={one} words={words} on={aggregation === one} usual={channel === null && usual?.aggregation === one}
            pick={() => turn(channel === null ? moved(view, dim, one, scope, remembered) : { ...view, over: { ...view.over, [dim]: one } })}
          />
        ))}
      {channel && <Steps dim={dim} scope={scope} view={view} turn={turn} of={of} on={on !== null} room={room} whole={whole} />}
    </Way>
  ) // prettier-ignore
}

/** The steps that a long scale is drawn in, or that each of its labels is. */
function Steps({ dim, scope, view, turn, of, on, room, whole }: { dim: string; scope: Scope; view: View; turn: Moves['turn']; on: boolean } & Pick<ReturnType<typeof stepping>, 'of' | 'room' | 'whole'>) {
  const { [dim]: set, ...others } = view.every
  const all = labels(scope, dim).length
  const auto = stepping({ ...view, every: others }, scope, dim).on
  const words = (every: string) => PARTS[every]?.words.toLowerCase() ?? (Number(every) ? `${every} ${dim}s` : every)
  const pick = (every: string) => turn({ ...view, every: every ? { ...others, [dim]: every } : others })
  const many = (isTooMany: boolean) => (isTooMany ? ' (too many to draw)' : '')
  return (
    <label>
      {on && 'of each'}
      <select aria-label={`Steps of ${dim}`} className={set ? 'on' : undefined} value={set ?? ''} onChange={(event) => pick(event.target.value)}>
        <option value="">{auto ? `${words(auto.every)}, as it fits` : `nothing, all ${all.toLocaleString('en')} fit`}</option>
        {whole && <option value="1" disabled={all > room}>nothing, all {all.toLocaleString('en')}{many(all > room)}</option>}
        {of.map((one) => <option key={one.every} value={one.every} disabled={one.points > room}>{words(one.every)}{many(one.points > room)}</option>)}
      </select>
    </label>
  ) // prettier-ignore
}

function Way({ title, name, note, isOdd, children }: { title: string; name: string; note?: string; isOdd?: boolean; children: ReactNode }) {
  return (
    <>
      <span>{title}</span>
      <div role="group" aria-label={name}>
        {children}
        {note && <small className={isOdd ? 'why odd' : 'why'}>{note}</small>}
      </div>
    </>
  )
}

interface Choice {
  words: string
  on: boolean
  pick: () => void
  /** What it does to other columns. */
  small?: string
  icon?: boolean
  usual?: boolean
}
const Option = ({ words, on, pick, small, icon, usual }: Choice) => (
  <button aria-current={on || undefined} onClick={pick}>
    <span>
      {icon && <Icon of={words} />}
      {words}
      {usual && <small>usual</small>}
    </span>
    {small && <small>{small}</small>}
  </button>
)

/** A feature that no column has, to pull a column on, or to be given one by its menu. */
function Unused({ channel, dims, scope, view, moves }: { channel: Channel; dims: string[]; scope: Scope; view: View; moves: Moves }) {
  const words = feature(view, channel)
  return (
    <div className="unused" data-channel={channel}>
      <Menu className="feature" button={<><Icon of={words} />+ {words}</>} name={`${words}: no column`} title="Drag it to a column, or click">
        {(close) => (
          <>
            <p>{words}: which column?</p>
            {dims.map((dim) => (
              <button key={dim} disabled={isAlone(view, dim) || !takes(view, scope, dim, channel)} onClick={() => (close(), moves.turn(moved(view, dim, channel, scope, moves.remembered)))}>
                <code>{dim}</code> <small>{wordsOf(view, scope, dim)}</small>
              </button>
            ))}
          </>
        )}
      </Menu>
    </div>
  ) // prettier-ignore
}

const Grip = () => (
  <svg className="grip" viewBox="0 0 6 12" aria-hidden="true">
    {[2, 6, 10].flatMap((y) => [1.5, 4.5].map((x) => <circle key={`${x} ${y}`} cx={x} cy={y} r="1" />))}
  </svg>
)

const ICONS: Record<string, ReactNode> = {
  'X axis': <path d="M2.5 2v9.5H14M11.5 9l2.5 2.5-2.5 2.5" />,
  'Y axis': <path d="M4.5 14.5V2.5M2 5l2.5-2.5L7 5M4.5 13H14" />,
  Colour: <g fill="currentColor" stroke="none"><circle cx="8" cy="5" r="3" /><circle cx="4.5" cy="11" r="3" opacity=".75" /><circle cx="11.5" cy="11" r="3" opacity=".5" /></g>,
  Pattern: <path d="M2 3.5h12M2 8h3.5M7.2 8h3.5M12.4 8H14M2 12.5h1M5 12.5h1M8 12.5h1M11 12.5h1M13.5 12.5h.5" />,
  Panels: <path d="M2 3h5v10H2zM9 3h5v10H9z" />,
  Sorted: <path d="M3 13V3M7 13V6M11 13V9" />,
  Place: <path d="M8 14.5S3.5 10 3.5 6.5a4.5 4.5 0 0 1 9 0C12.5 10 8 14.5 8 14.5zM8 7.2v-.1" />,
  Slices: <path d="M8 2.5a5.5 5.5 0 1 0 5.5 5.5H8z" />,
  From: <path d="M7 8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0zM7 8h7M11.5 5.5L14 8l-2.5 2.5" />,
  To: <path d="M14 8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0zM2 8h7M6.5 5.5L9 8l-2.5 2.5" />,
  Across: <path d="M2 4h12v8H2zM2 7.5h12" />,
  Down: <path d="M2 4h12v8H2zM6 4v8" />,
} // prettier-ignore
/** The sign of a feature, so that it is told from a column at a glance. A column has none. */
const Icon = ({ of }: { of: string }) => (ICONS[of] ? <svg className="icon" viewBox="0 0 16 16" aria-hidden="true">{ICONS[of]}</svg> : null) // prettier-ignore
