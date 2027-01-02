/** One entry of the model on screen: where each dimension goes, the chart, and what each case comes to. */
import { lazy, Suspense, useMemo, useRef, useState, type ReactNode } from 'react'

import { useDashboard, usePin, useSaveDashboard, useTile, type Cell, type Labels, type Row, type DrawnTile, type Table, type Tile } from './api'
import { listing, TileChart } from './chart'
import { Columns, MARKS, useMoves } from './Columns'
import { Grid, Pivot } from './DataTable'
import { Exports } from './Exports'
import { change, inUnit, short, slug, withUnit } from './format'
import { Loading, Menu, Problems, Segment, Whole } from './parts'
import { go, link, withParam } from './place'
import { isPart } from './steps'
import { BLANK, choices, closer, expressionIn, followingFilters, keeping, kindOf, nameOf, stepping, tileOf, type Scope, type View } from './view'
import { figuresIn, useFigureRows, useWorkspace } from './workspace'

/** KaTeX loads with the first math that is shown. Where it does not load, the math is there as it is written. */
const Tex = lazy(() => import('./Math').then(({ Tex }) => ({ default: Tex }), () => ({ default: ({ source }: { source: string }) => <pre>{source}</pre> })))

export function Explore() {
  const { scope, view, place, cases, error } = useWorkspace()
  const show = place.params.get('show')
  if (cases.length && !scope && show) {
    const text = expressionIn(show)
    return (
      <>
        <h1>{text ?? show}</h1>
        {text === null && <p className="lede">The model has no entry of that name. A price is written with its schema, as in dual.balance. Pick another one on the left.</p>}
        {error && <Problems error={error} />}
        {text !== null && !error ? (
          <p className="note">Reading the model…</p>
        ) : (
          <Formula key={show} show={text ?? show} pick={(next) => go(link('explore', '', withParam(place.params, 'show', [next])))} />
        )}
      </>
    )
  }
  if (!scope || !view) return <Unsolved />
  return <Explorer scope={scope} view={view} />
}

export function Unsolved() {
  return (
    <>
      <h1>Nothing is solved yet</h1>
      <p className="lede">Charts are drawn from the answers of the cases on the left. Solve them with the button at the top right.</p>
    </>
  )
}

function Explorer({ scope, view }: { scope: Scope; view: View }) {
  const { setView, reference } = useWorkspace()
  const moves = useMoves(scope, view)
  const { data, error, isPlaceholderData } = useTile(tileOf(view, scope))
  const origin = useOrigin(scope, view)
  const chart = useRef<HTMLDivElement>(null)
  const { entry } = scope
  const kind = kindOf(entry)
  const instead = (show: string) => setView({ ...view, show })
  const only = (dim: string, one: string) => moves.turn(view, keeping(scope, dim, scope.keep[dim]?.length === 1 && scope.keep[dim][0] === one ? scope.dims[dim]!.labels.map(String) : [one]))
  const alone = view.color && view.color !== scope.compared && !stepping(view, scope, view.color).on
  const zoom = (first: Cell, last: Cell) => {
    const [next, kept] = closer(view, scope, view.x!, first, last)
    moves.turn(next, { ...scope, ...kept })
  }
  return (
    <>
      <div className="head">
        <div>
          <h1>{nameOf(entry.table)}</h1>
          <p className="lede">
            {sentence(entry.description)}
            {kind === 'dual' && '. Shown is its price: how far the objective of a solve moves when the limit moves by one.'}
            {kind === 'terms' && (view.against ? '. Above zero, more goes in or less goes out. Below it, less goes in or more goes out.' : '. What goes in is above zero, and what goes out is below it.')}
          </p>
        </div>
        <Pinning scope={scope} view={view} origin={origin} shown={isPlaceholderData ? undefined : data} drawn={() => chart.current!} />
      </div>
      <Formula key={view.show} show={tileOf(view, scope).show!} pick={instead} />
      <div className="drawn-as">
        <Segment of={choices(view, scope).map((mark) => [mark, MARKS[mark]] as const)} on={view.mark!} pick={moves.draw} name="Draw as" />
        {(view.against ?? reference) && (
          <button className="toggle" aria-pressed={view.against !== null} title="Draw how far each number is from that of this case" onClick={() => setView({ ...view, against: view.against ? null : reference })}>
            Change from {view.against ?? reference}
          </button>
        )}
        {moves.misfit && (
          <span className="note" role="status">
            {moves.misfit}
          </span>
        )}
      </div>
      <Columns scope={scope} view={view} moves={moves} />
      {error || !data ? (
        <Loading error={error}>Reading the runs…</Loading>
      ) : (
        <Whole of={data} what="This chart" className={isPlaceholderData ? 'waiting' : undefined}>
          <div ref={chart}>
            <Drawing shown={data} labels={data.labels} pick={alone ? (one) => only(view.color!, one) : undefined} zoom={isPart(stepping(view, scope, view.x!).on) ? undefined : zoom} instead={instead} height={320} />
          </div>
          <Alike shown={data} cases={scope.cases} />
          {origin.lines.length > 0 && (
            <p className="note">
              {origin.fit
                ? `The dashboard also has ${origin.lines.length === 1 ? 'a line' : 'lines'} for ${listing(origin.lines)} over this, which an update keeps.`
                : `The dashboard has ${origin.lines.length === 1 ? 'a line' : 'lines'} for ${listing(origin.lines)}, which cannot go over this chart as it is now. An update leaves that out.`}
            </p>
          )}
        </Whole>
      )}
      <Figures />
    </>
  )
}

/** What is drawn, as it can be written: an entry by its name, or an expression over them. */
function Formula({ show, pick }: { show: string; pick: (show: string) => void }) {
  const [text, setText] = useState(show)
  const isNew = text.trim() !== '' && text.trim() !== show
  return (
    <form className="formula" onSubmit={(event) => (event.preventDefault(), isNew && pick(text.trim()))}>
      <label title="An entry, or any expression over them in the language of the model">
        Shown <input value={text} spellCheck={false} aria-label="Shown, an entry or an expression" onChange={(event) => setText(event.target.value)} onKeyDown={(event) => event.key === 'Escape' && setText(show)} />
      </label>
      {isNew && <button className="btn go">Draw</button>}
    </form>
  )
}

interface Drawable {
  shown: DrawnTile
  labels: Record<string, Row[string][]>
  pick?: (label: string) => void
  zoom?: (first: Cell, last: Cell) => void
  /** Draw another expression, where that is the one to look at. */
  instead?: (show: string) => void
  height?: number
  fills?: 'wanted' | 'least'
  as?: string
}

/** The rows of a tile as its chart or its table, with how they are aggregated and the notes on them under it; or the problem it has. */
export function Drawing({ shown, labels, pick, zoom, instead, height, fills, as = shown.mark }: Drawable) {
  const tile = useMemo(() => withUnit(shown), [shown])
  if ('problem' in tile) return <Problems error={tile.problem} />
  const { drawn_lines: lines = [] } = tile
  const aggregation = [tile.aggregation, ...lines.map((line) => 'rows' in line && line.aggregation && `The line ${line.name}: ${line.aggregation}`)].filter(Boolean).join(' ')
  const notes = [...(tile.notes ?? []), ...lines.flatMap((line) => ('rows' in line ? line.notes.map((one) => `The line ${line.name}: ${one}`) : []))]
  return (
    <>
      {as === 'table' ? <Pivot tile={tile} table={tile} labels={labels} /> : <TileChart tile={tile} table={tile} labels={labels} pick={pick} zoom={zoom} height={height} fills={fills} />}
      {aggregation && <p className="note aggregation">{aggregation}</p>}
      {notes.map((one) => (
        <p key={one} className="note warning">
          {one}
          {instead && tile.instead && one.includes(tile.instead) && (
            <button className="toggle" onClick={() => instead(tile.instead!)}>
              Draw that
            </button>
          )}
        </p>
      ))}
      {lines.map((line) => 'problem' in line && <Problems key={line.name} error={line.problem} />)}
    </>
  )
}

/** Say that cases have the very same numbers, whose lines would lie on each other. */
function Alike({ shown, cases }: { shown: DrawnTile; cases: string[] }) {
  const { project: { compared } } = useWorkspace()
  if (!('rows' in shown) || shown.against || cases.length < 2 || !(compared in shown.columns)) return null
  const numbers = cases.map((name) => JSON.stringify(shown.rows.filter((row) => row[compared] === name).map((row) => JSON.stringify({ ...row, [compared]: null })).sort()))
  const none = cases.filter((_, at) => numbers[at] === '[]')
  if (none.length) return <p className="note">{none.join(' and ')} {none.length === 1 ? 'has' : 'have'} no such entry.</p>
  return new Set(numbers).size === 1 ? <p className="note">{cases.join(' and ')} have the same numbers here.</p> : null
}

/** The tile of a dashboard that the chart was opened from, if any, and whether the lines it has go over the chart as it is now. */
function useOrigin(scope: Scope, view: View) {
  const { place } = useWorkspace()
  const [dashboard = '', at] = (place.params.get('from') ?? '').split(':')
  const { data } = useDashboard(at ? dashboard : '', new URLSearchParams())
  const tile = data?.tiles[Number(at)]
  const lines = tile?.lines ?? []
  const { data: drawn, error } = useTile(lines.length > 0 ? { ...tileOf(view, scope), lines } : null)
  return { dashboard, at: Number(at), tile, lines: lines.map((line) => line.title || nameOf(line.show)), fit: !error && !(drawn && 'rows' in drawn && drawn.drawn_lines?.some((line) => 'problem' in line)) }
}

/** The dashboards of the project in a menu, to put what is on screen on one of them. */
export function AddToDashboard({ pick, children }: { pick: (name: string) => void; children?: (close: () => void) => ReactNode }) {
  const { project } = useWorkspace()
  return (
    <Menu button="Add to dashboard" className="btn">
      {(close) => (
        <>
          {Object.entries(project.dashboards).map(([name, title]) => (
            <button key={name} onClick={() => (close(), pick(name))}>
              {title}
            </button>
          ))}
          {children?.(close)}
        </>
      )}
    </Menu>
  )
}

interface Pinned {
  scope: Scope
  view: View
  origin: ReturnType<typeof useOrigin>
  /** The chart once it is there, and where it is. */
  shown: (DrawnTile & { labels: Labels }) | undefined
  drawn: () => HTMLElement
}
/** Keep the chart: as a file, in place of the tile it was opened from, on a dashboard that is there, or on a new one. */
function Pinning({ scope, view, origin: { dashboard, at, tile: from, fit }, shown, drawn }: Pinned) {
  const { project } = useWorkspace()
  const pin = usePin()
  const save = useSaveDashboard()
  const [failure, setFailure] = useState<unknown>(null)
  const title = (scope.entry.description || nameOf(view.show)) + (view.against ? `, change from ${view.against}` : '')
  /** Where the tile was that it takes the place of, and how it looked, if it is still the same kind of chart. */
  const looks = (like: Tile = BLANK) => ({
    place: like.place,
    lines: fit ? like.lines : [],
    ...(like.mark === tileOf(view, scope, '').mark && { axis: like.axis, order: like.order }),
    ...(like.duration?.toSorted().join() === tileOf(view, scope, '').duration?.toSorted().join() && { lasts: like.lasts }),
  })
  const tile = (filters: Parameters<typeof followingFilters>[1], like?: Tile) =>
    followingFilters({ ...tileOf(view, scope, like?.title ?? sentence(title)), ...looks(like), unit: scope.entry.unit === null ? (like?.unit ?? '') : '', description: like?.description ?? '' }, filters)
  const open = (name: string) => ({ onSuccess: () => go(link('dashboards', name)) })
  const add = (name: string, at?: number) => pin.mutate({ name, at, tile: ({ filters, tiles }) => tile(filters, at === undefined ? undefined : tiles[at]) }, open(name))
  const create = (title: string) => {
    const name = slug(title)
    const tiles = [{ was: null, tile: tile([{ column: project.compared, pick: 'many' }]) }]
    save.mutate({ name, dashboard: { digest: null, title, description: '', filters: { [project.compared]: 'many' }, tiles } }, open(name))
  }
  const error = pin.error ?? save.error ?? failure
  return (
    <div className="act">
      {from?.show && (
        <button className="btn go" disabled={pin.isPending} onClick={() => add(dashboard, at)}>
          Update “{from.title}”
        </button>
      )}
      <Menu button="Export" className="btn" disabled={!shown || 'problem' in shown}>
        {(close) => shown && <Exports title={sentence(title)} shown={{ ...shown, title: sentence(title) }} labels={shown.labels} drawn={drawn} close={close} fail={setFailure} />}
      </Menu>
      <AddToDashboard pick={add}>
        {(close) => (
          <form onSubmit={(event) => (event.preventDefault(), close(), create(String(new FormData(event.currentTarget).get('title')).trim()))}>
            <input name="title" required placeholder="A new dashboard" aria-label="Title of a new dashboard" />
            <button className="btn">Create</button>
          </form>
        )}
      </AddToDashboard>
      {error !== null && <Problems error={error} />}
    </div>
  )
}

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

/** The key figures of the cases on the page, each beside how far it is from the reference. */
function Figures() {
  const table = useFigureRows()
  return (
    table && (
      <section className="figures" aria-label="Key figures">
        <FigureTable table={table} />
        <p className="note">{table.note}</p>
      </section>
    )
  )
}

/** A row a case, by its *names* where they differ from its labels, and a column a figure. */
export function FigureTable({ table, names = {} }: { table: Table; names?: Record<string, string> }) {
  const { project } = useWorkspace()
  const figures = figuresIn(table)
  const [reference] = table.rows
  const changeOf = (figure: string, row: Row) => (typeof reference![figure] === 'number' && typeof row[figure] === 'number' ? change(reference![figure], row[figure]) : '')
  const changing = figures.filter((figure) => table.rows.some((row) => changeOf(figure, row) !== ''))
  return (
    <Grid head={['', ...figures.map((figure) => figure.replaceAll('_', ' '))]} label="Key figures">
      {table.rows.map((row) => {
        const name = String(row[project.compared])
        return (
          <tr key={name}>
            <th scope="row">{names[name] ?? name}</th>
            {figures.map((figure) => (
              <td key={figure}>
                <b>{typeof row[figure] === 'number' ? short(row[figure] + 0) : '–'}</b>
                {changing.includes(figure) && <small className="change">{changeOf(figure, row)}</small>}
              </td>
            ))}
          </tr>
        )
      })}
    </Grid>
  )
}

/** The right side: what the entry is, its math, and what it is made from and used by. */
export function Details() {
  const { scope, entries, linkTo } = useWorkspace()
  if (!scope) return null
  const { entry } = scope
  const kind = kindOf(entry)
  const used = entries.filter((one) => one.uses.includes(entry.table) && kindOf(one) !== 'terms').map((one) => one.table)
  const links = (some: string[]) => (
    <div className="links">
      {some.map((table) => (
        <a key={table} href={linkTo(table)} title={entries.find((one) => one.table === table)?.description}>
          <code>{nameOf(table)}</code>
        </a>
      ))}
    </div>
  )
  return (
    <>
      <h2>{nameOf(entry.table)}</h2>
      {entry.description && <p>{sentence(entry.description)}</p>}
      <p className="note">{[entry.dims.length ? entry.dims.join(' × ') : 'one number a run', inUnit(entry.unit) && `in ${entry.unit}`].filter(Boolean).join(', ')}</p>
      {entry.only.length > 0 && <p className="note">Only {entry.only.join(' and ')} {entry.only.length === 1 ? 'has' : 'have'} it.</p>}
      {entry.is_shared && <p className="note">The model has one for every {scope.compared}, so all that were solved as one show the same.</p>}
      {entry.tex && (
        <>
          <h3>{kind === 'dual' || kind === 'terms' ? 'The constraint' : kind === 'expression' || kind === 'evaluate' ? 'How it is worked out' : 'Its bounds'}</h3>
          <Suspense fallback={<p className="note">Typesetting…</p>}>
            <Tex source={entry.tex} />
          </Suspense>
        </>
      )}
      {entry.uses.length > 0 && (
        <>
          <h3>Made from</h3>
          {links(entry.uses)}
        </>
      )}
      {used.length > 0 && (
        <>
          <h3>Used by</h3>
          {links(used)}
        </>
      )}
      {entry.text && (
        <>
          <h3>Where it comes from</h3>
          <code>{entry.file}</code>
          <pre>{entry.text.trim()}</pre>
        </>
      )}
    </>
  )
}
