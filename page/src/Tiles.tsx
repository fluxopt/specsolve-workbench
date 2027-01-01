/** The tiles of a dashboard on its grid: moved, resized and written in here, and nothing of it leaves the page until it is saved. */
import { useCallback, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import GridLayout, { type EventCallback } from 'react-grid-layout'

import 'react-grid-layout/css/styles.css'

import { dashboardFile, newId, useTileTexts, type Dashboard, type DrawnTile, type EditedTile, type SavedDashboard, type Tile } from './api'
import { Drawing } from './Explore'
import { inUnit } from './format'
import { COLUMNS, GAP, laid, nudged, pixelsOf, ROW, ROWS, rowsFor, settled, spoken } from './grid'
import { withLines } from './lines'
import { Dialog, Menu, Problems, Segment, Snippet, useSize, Whole, Words } from './parts'
import { go, link } from './place'
import { saveNumbers, savePicture } from './save'
import { keep as query } from './Sql'
import { Differences, KeyFigures } from './Summary'
import { nameOf, paramsOf, viewOf } from './view'
import { useWorkspace } from './workspace'

/** A dashboard narrower than this has its tiles under each other. */
const NARROW = 620
const STEPS: Record<string, readonly [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }

interface Tiling {
  tiles: EditedTile[]
  dashboard: Dashboard
  /** The dashboard with all that has changed since, as it would be saved. */
  file: SavedDashboard
  name: string
  /** The tile that was just added, by its id. */
  added: string | null
  /** Change the tiles. *of* is what the change is of, where more of the same is one step with it. */
  edit: (tiles: EditedTile[], of?: string) => void
}

export function Tiles({ tiles, dashboard, file, name, added, edit }: Tiling) {
  const [box, size] = useSize<HTMLDivElement>()
  const [needs, setNeeds] = useState<Record<string, number>>({})
  const [status, setStatus] = useState('')
  /** The tile whose text is shown, by its id. */
  const [read, setRead] = useState<string | null>(null)
  const reading = tiles.findIndex((one) => one.id === read)
  /** What becomes known of the heights while a tile is under the pointer: a narrower text is higher, which nobody asked to be written. */
  const held = useRef<Record<string, number> | null>(null)
  const need = useCallback((id: string, rows: number) => {
    if (held.current) held.current[id] = rows
    else setNeeds((before) => (before[id] === rows ? before : { ...before, [id]: rows }))
  }, [])
  const boxes = useMemo(() => laid(tiles, needs), [tiles, needs])
  const hold = () => void (held.current = {})
  const release: EventCallback = (now, _, moved) => {
    const found = held.current
    held.current = null
    if (moved) edit(settled(tiles, now, moved.i, needs))
    if (found) setNeeds((before) => ({ ...before, ...found }))
  }
  const nudge = (id: string, event: KeyboardEvent<HTMLButtonElement>) => {
    const step = STEPS[event.key]
    if (!step || event.ctrlKey || event.metaKey || event.altKey) return
    event.preventDefault()
    const tile = event.currentTarget.closest('.place')!
    const now = nudged(boxes, id, step, event.shiftKey)
    if (now === boxes) return setStatus('It cannot go further there.')
    edit(settled(tiles, now, id, needs), `place of ${id}`)
    requestAnimationFrame(() => void Promise.allSettled(tile.getAnimations().map((one) => one.finished)).then(() => tile.scrollIntoView({ block: 'nearest' })))
    setStatus(spoken(now.find((one) => one.i === id)!))
  }
  const stacked = size !== null && size[0] < NARROW
  const cards = tiles.map((one, at) => (
    <div key={one.id} className="place" style={stacked ? { height: pixelsOf(boxes[at]!.h) } : undefined}>
      <TileCard
        edited={one}
        dashboard={dashboard}
        name={name}
        need={need}
        fresh={one.id === added}
        change={(tile, of) => edit(tiles.with(at, { ...one, tile: { ...one.tile, ...tile } }), of && `${of} of ${one.id}`)}
        nudge={stacked ? undefined : (event) => nudge(one.id, event)}
        text={() => setRead(one.id)}
        copy={() => edit(tiles.toSpliced(at + 1, 0, { ...one, id: newId(), was: null, tile: { ...one.tile, title: one.tile.title && `${one.tile.title} (copy)`, place: { ...one.tile.place, left: null } } }))}
        remove={tiles.length > 1 ? (of) => edit(tiles.toSpliced(at, 1), of && `${of} of ${one.id}`) : undefined}
      />
    </div>
  ))
  return (
    <div ref={box} className="tiles">
      {stacked ? (
        <div className="stack">{cards}</div>
      ) : (
        size && (
          <GridLayout
            width={size[0]}
            layout={boxes}
            gridConfig={{ cols: COLUMNS, rowHeight: ROW, margin: [GAP, GAP], containerPadding: [0, 0] }}
            dragConfig={{ handle: '.tile header', cancel: 'header > :not(.grip)' }}
            onDragStart={hold}
            onDragStop={release}
            onResizeStart={hold}
            onResizeStop={release}
          >
            {cards}
          </GridLayout>
        )
      )}
      <p className="unseen" role="status">
        {status}
      </p>
      {reading >= 0 && <TileText name={name} file={file} at={reading} close={() => setRead(null)} />}
    </div>
  )
}

/** The lines of the file that one tile is, to be read or copied. */
function TileText({ name, file, at, close }: { name: string; file: SavedDashboard; at: number; close: () => void }) {
  const { data, error } = useTileTexts(name, file)
  const { line, text } = data?.tiles[at] ?? {}
  return (
    <Dialog title={nameOfTile(file.tiles[at]!.tile)} close={close}>
      {error && <Problems error={error} />}
      {data && text !== undefined && (
        <>
          <Snippet file={data.saved ? `${dashboardFile(name)}, line ${line}` : dashboardFile(name)} text={text} />
          {!data.saved && <p className="note">{data.there ? 'So it will be in the file once the dashboard is saved.' : 'The project has no such file yet. It gets one with the first change that is saved.'}</p>}
          <p className="note">
            The command <code>workbench guide</code> explains every key.
          </p>
        </>
      )}
    </Dialog>
  )
}

interface Carded {
  edited: EditedTile
  dashboard: Dashboard
  name: string
  need: (id: string, rows: number) => void
  fresh: boolean
  change: (tile: Partial<Tile>, of?: string) => void
  /** What an arrow key does on the grip, where tiles can be moved. */
  nudge?: (event: KeyboardEvent<HTMLButtonElement>) => void
  /** Show the lines of the file that it is. */
  text: () => void
  copy: () => void
  remove?: (of?: string) => void
}

/** The name of a tile for somebody who does not see it. */
const nameOfTile = ({ title, text }: Tile) => title || (text ?? '').replace(/^[\s#>*-]+/, '').split('\n')[0]!.slice(0, 60) || 'Text'

/** One tile: its chart, with the numbers behind it one click away, and the way back to where it can be changed. */
function TileCard({ edited: { id, was, drawn, tile }, dashboard, name, need, fresh, change, nudge, text, copy, remove }: Carded) {
  const { cases, project } = useWorkspace()
  const [as, setAs] = useState<'chart' | 'table'>('chart')
  const [writing, write] = useState(fresh && tile.text !== null)
  const [described, describe] = useState(false)
  const [failure, setFailure] = useState<unknown>(null)
  /** As the server drew it, with all that has changed since, which may be that its lines are gone. */
  const shown = useMemo(() => ({ ...(drawn === null ? null : dashboard.tiles[drawn]), ...tile, ...(tile.lines.length === 0 && { drawn_lines: [] }) }) as DrawnTile, [dashboard, drawn, tile])
  const words = nameOfTile(tile)
  const own = tile.place.height !== null
  const fits = !own && as === 'chart'
  const card = useHeight(fits, tile.facet === null && tile.mark !== 'table' ? ROWS : 1, (rows) => need(id, rows))
  useLayoutEffect(() => {
    if (fresh) card.current?.scrollIntoView({ block: 'nearest' })
  }, [fresh, card])
  const open = () => {
    if (tile.show === null) {
      query({ sql: tile.view!, tile })
      go(link('sql'))
      return
    }
    const found = viewOf(tile, dashboard.filters, project.compared)
    go(link('explore', '', { ...paramsOf(found.view, found.kept, found.cases.length ? found.cases : cases), ...(was !== null && { from: `${name}:${was}` }) }))
  }
  const done = () => (tile.text!.trim() === '' && remove ? remove('text') : write(false))
  return (
    <section ref={card} className={`tile ${tile.text === null ? '' : 'bare'} ${fits ? '' : 'own'}`} aria-label={words}>
      <header>
        {nudge && (
          <button className="grip" aria-label={`Move ${words}`} title="Drag to move. Arrow keys move it, and with Shift they resize it" onKeyDown={nudge}>
            ⠿
          </button>
        )}
        {tile.text === null || tile.title ? (
          <input className="title" aria-label={`Title of ${words}`} value={tile.title} onChange={(event) => change({ title: event.target.value }, 'title')} />
        ) : (
          <span className="title" />
        )}
        {tile.mark !== 'table' && 'rows' in shown && <Segment of={[['chart', 'Chart'], ['table', 'Table']] as const} on={as} pick={setAs} name={`${words} as`} />}
        {(tile.show ?? tile.view) !== null && (
          <button title={tile.show ? `Open ${nameOf(tile.show)} in the explorer` : `Open the view ${tile.view}`} onClick={open}>
            Open
          </button>
        )}
        {tile.text !== null && !writing && <button onClick={() => write(true)}>Edit</button>}
        <Menu button="⋯" name={`More for ${words}`}>
          {(close) => (
            <>
              <button onClick={() => (close(), copy())}>Duplicate</button>
              {tile.text === null && tile.description === '' && <button onClick={() => (close(), describe(true))}>Describe</button>}
              {own && <button onClick={() => (close(), change({ place: { ...tile.place, height: null } }))}>As high as its content</button>}
              {'rows' in shown && <button onClick={() => (close(), saveNumbers(words, withLines(shown)))}>Numbers as CSV</button>}
              <button onClick={() => (close(), setFailure(null), void savePicture(words, card.current!).catch(setFailure))}>Picture as PNG</button>
              <button onClick={() => (close(), text())}>Show YAML</button>
              {tile.lines.length > 0 && <button onClick={() => (close(), change({ lines: [] }))}>Without {tile.lines.length === 1 ? 'its line' : 'its lines'}</button>}
              <button disabled={!remove} title={remove ? undefined : 'A dashboard keeps its last tile'} onClick={() => (close(), remove!())}>
                Remove
              </button>
              {'rows' in shown && tile.mark !== 'table' && <Look tile={tile} unit={shown.derived_unit ?? ''} change={change} />}
            </>
          )}
        </Menu>
      </header>
      {(tile.description || described) && (
        <textarea
          className="note about-it"
          rows={1}
          autoFocus={described}
          aria-label={`Description of ${words}`}
          value={tile.description}
          onChange={(event) => change({ description: event.target.value }, 'description')}
          onBlur={() => describe(false)}
        />
      )}
      {failure !== null && <Problems error={failure} />}
      <div className="body">
        <Whole of={shown} what="This tile" className="inside">
          {tile.text !== null ? (
            writing ? (
              <textarea
                className="writing"
                autoFocus
                rows={tile.text.split('\n').length + 1}
                aria-label="Text, in Markdown"
                placeholder="Write in Markdown: # a heading, **bold**, - a list, [a link](https://…)"
                value={tile.text}
                onChange={(event) => change({ text: event.target.value }, 'text')}
                onBlur={done}
                onKeyDown={(event) => event.key === 'Escape' && done()}
              />
            ) : (
              <div onDoubleClick={() => write(true)}>
                <Words markdown={tile.text} />
              </div>
            )
          ) : tile.summary === 'figures' ? (
            <KeyFigures />
          ) : tile.summary ? (
            <Differences />
          ) : (
            <Drawing shown={shown} labels={dashboard.labels} as={as === 'table' ? 'table' : tile.mark} height={230} fills={fits ? 'wanted' : 'least'} />
          )}
        </Whole>
      </div>
    </section>
  )
}

/** An end of an axis as it is typed: nothing for one that the rows decide, or `undefined` for what is no number. */
const typed = (text: string) => (text.trim() === '' ? null : Number.isFinite(Number(text)) ? Number(text) : undefined)

/** How a chart is drawn beyond what it is of. Each is there at once, as soon as it makes sense. */
function Look({ tile, unit, change }: { tile: Tile; /** The unit that the spec gives it. */ unit: string; change: Carded['change'] }) {
  const [ends, setEnds] = useState(() => (tile.axis ?? [null, null]).map((end) => (end === null ? '' : String(end))) as [string, string])
  const [wrong, setWrong] = useState('')
  const put = (at: 0 | 1, text: string) => {
    const now = ends.with(at, text) as [string, string]
    setEnds(now)
    const [from, to] = now.map(typed)
    const stands = tile.mark !== 'line' && tile.mark !== 'cells'
    const why =
      from === undefined || to === undefined ? 'Write a number, or leave it empty.'
      : from !== null && to !== null && from >= to ? 'It has to start below its end.'
      : stands && ((from ?? 0) > 0 || (to ?? 0) < 0) ? 'Bars and areas start at 0. Draw lines to look closer.'
      : '' // prettier-ignore
    setWrong(why)
    if (!why) change({ axis: from === null && to === null ? null : [from!, to!] }, 'axis')
  }
  return (
    <div className="look">
      <fieldset>
        <legend>{tile.mark === 'cells' ? 'Colours' : 'Axis'}</legend>
        <label>
          from <input inputMode="decimal" placeholder="auto" value={ends[0]} onChange={(event) => put(0, event.target.value)} />
        </label>
        <label>
          to <input inputMode="decimal" placeholder="auto" value={ends[1]} onChange={(event) => put(1, event.target.value)} />
        </label>
        {wrong && <p role="alert">{wrong}</p>}
      </fieldset>
      {(tile.mark === 'bar' || tile.mark === 'grouped' || tile.mark === 'cells') && (
        <label>
          <input type="checkbox" checked={tile.order === 'size'} onChange={(event) => change({ order: event.target.checked ? 'size' : null })} /> Largest first
        </label>
      )}
      <label>
        Unit <input value={tile.unit} placeholder={inUnit(unit) || 'none'} onChange={(event) => change({ unit: event.target.value }, 'unit')} />
      </label>
    </div>
  )
}

/**
 * Tell how many rows a tile needs to show all that is in it, *least* of them at any rate, as long as it *fits* itself.
 *
 * A chart takes what is left of its tile, so what it needs is the lowest it can be rather than what it has.
 */
function useHeight(fits: boolean, least: number, tell: (rows: number) => void) {
  const card = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    if (!fits) return
    const body = card.current!.querySelector<HTMLElement>('.body')!
    const inside = body.firstElementChild as HTMLElement
    const panels = inside.querySelector<HTMLElement>('.panels')
    const look = () => {
      const spare = panels ? panels.offsetHeight - parseFloat(getComputedStyle(panels).minHeight) : 0
      const around = parseFloat(getComputedStyle(card.current!).paddingBottom) + 2
      tell(Math.max(least, rowsFor(body.offsetTop + inside.offsetHeight - spare + around)))
    }
    look()
    const watch = new ResizeObserver(look)
    watch.observe(inside)
    if (panels) watch.observe(panels)
    return () => watch.disconnect()
  })
  return card
}
