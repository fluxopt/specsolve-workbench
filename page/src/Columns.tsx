/** The columns of an entry beside each other, each with what it is on the chart, or with what it shows while it is off it. */
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react'

import type { How } from './api'
import { label } from './format'
import { Menu } from './parts'
import { isPart, PARTS } from './steps'
import { across, again, CHANNELS, drawnAs, held, isDrawn, isJoined, isLong, labels, marks, misfit, moved, SCENARIO, stepping, traded, usual, without, type Channel, type Drawn, type Left, type Scope, type View } from './view'
import { useWorkspace } from './workspace'

export const MARKS: Record<Drawn, string> = { area: 'Area', line: 'Line', duration: 'Duration curve', bar: 'Bars', cells: 'Heat map', days: 'Hour by day', map: 'Map', table: 'Table' }
const FEATURES: Record<Channel, string> = { x: 'X axis', color: 'Colour', facet: 'Panels' }
/** What a channel is called where it is not what its name says. */
const OTHERS: Partial<Record<Drawn, Partial<Record<Channel, string>>>> = {
  cells: { color: 'Y axis' }, days: { color: 'Y axis' }, duration: { x: 'Sorted' }, map: { x: 'Place', color: 'Slices' }, table: { x: 'Across', color: 'Down' },
} // prettier-ignore
const HOWS: [How, string][] = [['sum', 'Sum'], ['mean', 'Average'], ['max', 'Highest'], ['min', 'Lowest']]
const HOW = Object.fromEntries(HOWS) as Record<How, string>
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
  const how = HOW[view.over[dim] ?? 'mean'].toLowerCase()
  if (isPart(on)) return `${how} by ${on.every.slice(1)}`
  return on.every in PERIODS ? `${PERIODS[on.every]} ${how}` : `${how} of ${on.every} ${dim}s`
}

/** What *dim* shows while it is off the chart. */
const shows = (view: View, dim: string) => (view.over[dim] ? `${HOW[view.over[dim]].toLowerCase()} of all` : label(view.at[dim] ?? null))

/** All that *dim* is in *view*, in a few words. */
function said(view: View, scope: Scope, dim: string): string {
  const channel = channelOf(view, dim)
  return channel ? [feature(view, channel), stepped(view, scope, dim)].filter(Boolean).join(', ') : shows(view, dim)
}

const known = (view: View, { entry, cases }: Scope) => [...entry.dims, ...(cases.length > 1 || isDrawn(view, SCENARIO) ? [SCENARIO] : [])]

/**
 * The moves a reader makes, over what was there before: a column that comes off the chart shows what it did when it was
 * last off it, and the chart that was asked for is drawn again as soon as it can be.
 */
export function useMoves(scope: Scope, view: View) {
  const { setView } = useWorkspace()
  const before = useRef<Left & { show: string }>({ show: '', at: {}, over: {} })
  useEffect(() => {
    if (before.current.show !== view.show) Object.assign(before.current, { show: view.show, at: {}, over: {} })
    const { at, over } = before.current
    for (const dim of known(view, scope).filter((one) => !isDrawn(view, one))) {
      delete at[dim]
      delete over[dim]
      if (view.over[dim]) over[dim] = view.over[dim]
      else if (view.at[dim] !== undefined) at[dim] = view.at[dim]
    }
  })
  /** The chart that was asked for, and the one it became. If there is another now, it did not come from here. */
  const asked = useRef<{ show: string; mark: Drawn; became: Drawn } | null>(null)
  const isOurs = asked.current?.show === view.show && asked.current.became === view.mark && !marks(view, scope).includes(asked.current.mark)
  const wanted = isOurs ? asked.current!.mark : view.mark!
  const go = (next: View, mark: Drawn) => {
    asked.current = { show: next.show, mark, became: next.mark! }
    setView(next)
  }
  return {
    left: before.current as Left,
    wanted,
    /** Why the chart that was asked for is not the one there is. */
    misfit: wanted === view.mark ? null : `${MARKS[wanted]} does not fit: ${misfit(wanted, view, scope)}.`,
    turn: (next: View) => go(again(next, wanted, scope), wanted),
    draw: (mark: Drawn) => go(drawnAs(view, mark, scope, before.current), mark),
  }
}
type Moves = ReturnType<typeof useMoves>

/** Where a pull starts or ends: at a column, or at a feature that no column has. */
type Spot = { dim: string } | { channel: Channel }
const spotOf = ({ dim, channel }: DOMStringMap): Spot => (dim ? { dim } : { channel: channel as Channel })

/** *view* once what is at *from* was pulled to *to*, or `null` where that comes to nothing. */
function pulled(view: View, scope: Scope, left: Left, from: Spot, to: Spot): View | null {
  if ('dim' in from && 'dim' in to) {
    const next = traded(view, from.dim, to.dim, scope, left)
    return [from.dim, to.dim].every((dim) => said(next, scope, dim) !== said(view, scope, dim)) ? next : null
  }
  if ('channel' in from && 'channel' in to) return null
  const [dim, channel] = 'dim' in from ? [from.dim, (to as { channel: Channel }).channel] : [(to as { dim: string }).dim, from.channel]
  return isAlone(view, dim) ? null : moved(view, dim, channel, scope, left)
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
  const { left, turn, wanted } = moves
  const [pull, setPull] = useState<Pull | null>(null)
  const start = useRef<{ from: Spot; channel: Channel | null; x: number; y: number; boxes: { spot: Spot; box: DOMRect }[] } | null>(null)
  const { from, over } = pull ?? {}
  const next = useMemo(() => {
    const made = from && over ? pulled(now, scope, left, from, over) : null
    return made && again(made, wanted, scope)
  }, [now, scope, left, from, over, wanted])
  const view = next ?? now
  const isPulled = pull !== null
  const open = useMemo(() => new Set(from ? known(now, scope).filter((dim) => pulled(now, scope, left, from, { dim })) : []), [now, scope, left, from])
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
  const move = (event: PointerEvent<HTMLDivElement>) => {
    if (!start.current) return
    // It was let go where the columns do not hear of it.
    if (!event.buttons) return stop()
    const { from, channel, x, y, boxes } = start.current
    const at: Pull['at'] = [event.clientX, event.clientY]
    if (!pull && Math.hypot(at[0] - x, at[1] - y) < 5) return
    if (!pull) event.currentTarget.setPointerCapture(event.pointerId)
    const over = boxes.find(({ box }) => at[0] >= box.left && at[0] <= box.right && at[1] >= box.top && at[1] <= box.bottom)?.spot ?? null
    setPull({ from, channel, over, at })
  }
  const drop = () => {
    if (next) turn(next)
    stop()
  }

  const dims = known(now, scope)
  const unused = (of: View) => CHANNELS.filter((one) => of[one] === null && !(one === 'color' && of.mark === 'days') && !(one === 'x' && of.sorted.length))
  // Where a feature finds a column its place stays, so that nothing moves under the pointer.
  const free = [...unused(view), ...Array<null>(Math.max(0, unused(now).length - unused(view).length)).fill(null)]
  return (
    <div className={isPulled ? 'columns pulling' : 'columns'} role="group" aria-label="Columns" onPointerDown={press} onPointerMove={move} onPointerUp={drop} onPointerCancel={stop}>
      {dims.map((dim) => (
        <Card key={`${now.show} ${dim}`} dim={dim} scope={scope} view={view} moves={moves} isNext={next !== null && said(next, scope, dim) !== said(now, scope, dim)} isPulled={isPulled} isOpen={open.has(dim)} />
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
  const { turn, left } = moves
  const channel = channelOf(view, dim)
  const text = said(view, scope, dim)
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
  const ways = (close: () => void) => <Ways dim={dim} scope={scope} view={view} moves={moves} close={close} />
  return (
    <div className={['column', channel && 'drawn', isNext && 'next', isOpen && 'open'].filter(Boolean).join(' ')} data-dim={dim} role="group" aria-label={`Column ${dim}`} ref={now}>
      <div>
        <code title={scope.dims[dim]?.description}>{dim}</code>
        {steps && (
          <Menu button={steps} className="value" name={`${dim}, ${steps}`}>
            {ways}
          </Menu>
        )}
      </div>
      <div>
        <Menu
          button={channel ? <><Grip /><Icon of={feature(view, channel)} />{feature(view, channel)}</> : shows(view, dim)}
          className={channel ? 'feature' : 'value'}
          name={`${dim}: ${channel ? feature(view, channel) : shows(view, dim)}`}
          title={channel ? 'Drag it to another column, or click' : undefined}
        >
          {ways}
        </Menu>
        {view.mark === 'days' && view.x === dim && (
          <span className="feature" title="The hour of the day">
            <Icon of="Y axis" />Y axis
          </span>
        )}
        {channel && !isAlone(view, dim) && (
          <button className="off" aria-label={`Take ${dim} off the chart`} title={`Take ${dim} off the chart`} onClick={() => turn(without(view, dim, scope, left))}>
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
    </div>
  ) // prettier-ignore
}

/** What a move does to the other columns, in the words of their cards. */
const besides = (view: View, next: View, dim: string, scope: Scope) =>
  known(view, scope).filter((other) => other !== dim && said(next, scope, other) !== said(view, scope, other)).map((other) => `${other}: ${said(next, scope, other)}`).join(', ') // prettier-ignore

/** All that can be done with a column, a row for each kind of thing. */
function Ways({ dim, scope, view, moves, close }: { dim: string; scope: Scope; view: View; moves: Moves; close: () => void }) {
  const { turn, left, wanted } = moves
  const channel = channelOf(view, dim)
  const maths = isJoined(scope, dim) ? scope.entry.usual[dim] : undefined
  const some = labels(scope, dim)
  const to = (next: View) => () => (close(), turn(next))
  const other = (next: View) => besides(view, again(next, wanted, scope), dim, scope)
  const one = view.at[dim] ?? left.at[dim] ?? usual(scope, dim)
  const { on, of, room, whole } = stepping(view, scope, dim)
  const every = (step: string | null) => {
    const { [dim]: _, ...others } = view.every
    return to({ ...view, every: step === null ? others : { ...others, [dim]: step } })
  }
  const auto = channel ? stepping({ ...view, every: {} }, scope, dim).on : null
  const step = (every: string) => PARTS[every]?.words ?? (Number(every) ? `${every} ${dim}s` : every.charAt(0).toUpperCase() + every.slice(1))
  const heir = isAlone(view, dim) ? held(view, dim, one, scope, left).x : dim
  return (
    <div className="ways">
      <Way title="As" name={`${dim} as`}>
        {CHANNELS.map((one) => {
          const next = channel === one ? view : moved(view, dim, one, scope, left)
          return <Option key={one} words={feature(view, one)} on={channel === one} pick={to(next)} small={channel === one ? '' : other(next)} icon />
        })}
      </Way>
      {channel && stepped(view, scope, dim) && (
        <>
          <Way title="In steps of" name={`Steps of ${dim}`}>
            <Option words={auto ? `As it fits: ${step(auto.every).toLowerCase()}` : 'As it fits: all'} on={!view.every[dim]} pick={every(null)} />
            {whole && <Option words={`All ${some.length.toLocaleString('en')}`} on={view.every[dim] === '1'} pick={every('1')} tooMany={some.length > room} />}
            {of.map((one) => (
              <Option key={one.every} words={step(one.every)} on={view.every[dim] === one.every} pick={every(one.every)} tooMany={one.points > room} />
            ))}
          </Way>
          {on && (
            <Way title="Each step shows" name={`What is drawn of each step of ${dim}`}>
              {HOWS.map(([how, words]) => (
                <Option key={how} words={words} on={(view.over[dim] ?? 'mean') === how} pick={to({ ...view, over: { ...view.over, [dim]: how } })} />
              ))}
            </Way>
          )}
        </>
      )}
      <Way title={isJoined(scope, dim) ? 'Aggregate' : 'Or'} note={maths?.why && `${HOW[maths.how]} is usual: ${maths.why}.`}>
        {isJoined(scope, dim) &&
          HOWS.map(([how, words]) => (
            <Option key={how} words={words} on={!channel && view.over[dim] === how} pick={to(moved(view, dim, how, scope, left))} usual={maths?.how === how} />
          ))}
        <One dim={dim} of={some} on={view.at[dim]} pick={(one, isDone) => (isDone && close(), turn(held(view, dim, one, scope, left)))} />
      </Way>
      {heir !== dim && (
        <p>
          Something has to run across. If {dim} leaves the chart, {heir} takes its place.
        </p>
      )}
    </div>
  ) // prettier-ignore
}

/** One label of a column, out of two or of thousands. The browser's own list finds one by its first letters, and a phone has its own way to show it. */
function One({ dim, of, on, pick }: { dim: string; of: string[]; on: string | undefined; pick: (one: string, isDone: boolean) => void }) {
  // The arrow keys go through the labels one by one, so the menu stays for them.
  const byKey = useRef(false)
  return (
    <select
      className={on === undefined ? undefined : 'on'} aria-label={`Select ${dim}`} value={on ?? ''}
      onPointerDown={() => (byKey.current = false)} onKeyDown={() => (byKey.current = true)} onChange={(event) => pick(event.target.value, !byKey.current)}
    >
      {on === undefined && <option value="" disabled hidden>Select {dim}</option>}
      {of.map((one) => <option key={one} value={one}>{label(one)}</option>)}
    </select>
  ) // prettier-ignore
}

function Way({ title, name = title, note, children }: { title: string; name?: string; note?: string; children: ReactNode }) {
  return (
    <>
      <span>{title}</span>
      <div role="group" aria-label={name}>
        {children}
        {note && <small className="why">{note}</small>}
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
  tooMany?: boolean
}
const Option = ({ words, on, pick, small, icon, usual, tooMany }: Choice) => (
  <button aria-current={on || undefined} disabled={tooMany} title={tooMany ? 'There is room for them once you look closer' : undefined} onClick={pick}>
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
              <button key={dim} disabled={isAlone(view, dim)} onClick={() => (close(), moves.turn(moved(view, dim, channel, scope, moves.left)))}>
                <code>{dim}</code> <small>{said(view, scope, dim)}</small>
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
  Panels: <path d="M2 3h5v10H2zM9 3h5v10H9z" />,
  Sorted: <path d="M3 13V3M7 13V6M11 13V9" />,
  Place: <path d="M8 14.5S3.5 10 3.5 6.5a4.5 4.5 0 0 1 9 0C12.5 10 8 14.5 8 14.5zM8 7.2v-.1" />,
  Slices: <path d="M8 2.5a5.5 5.5 0 1 0 5.5 5.5H8z" />,
  Across: <path d="M2 4h12v8H2zM2 7.5h12" />,
  Down: <path d="M2 4h12v8H2zM6 4v8" />,
} // prettier-ignore
/** The sign of a feature, so that it is told from a column at a glance. A column has none. */
const Icon = ({ of }: { of: string }) => (ICONS[of] ? <svg className="icon" viewBox="0 0 16 16" aria-hidden="true">{ICONS[of]}</svg> : null) // prettier-ignore
