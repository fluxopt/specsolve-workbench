/** One entry of the model on screen: where each dimension goes, the chart, and what each case comes to. */
import { lazy, Suspense, useMemo, useState } from 'react'

import { useDashboard, usePin, useProject, useSaveBoard, useTile, type Cell, type Row, type Shown, type Table, type Tile } from './api'
import { listing, TileChart } from './chart'
import { Columns, MARKS, useMoves } from './Columns'
import { Grid, Pivot } from './DataTable'
import { change, inUnit, short } from './format'
import { Menu, Problems, Segment, Whole } from './parts'
import { go, link, said } from './place'
import { isPart } from './steps'
import { BLANK, choices, closer, expressionIn, keeping, kindOf, nameOf, onBoard, stepping, tileOf, type Scope, type View } from './view'
import { figuresIn, useWorkspace } from './workspace'

/** KaTeX loads with the first maths that is shown. Where it does not load, the maths is there as it is written. */
const Tex = lazy(() => import('./Math').then(({ Tex }) => ({ default: Tex }), () => ({ default: ({ source }: { source: string }) => <pre>{source}</pre> })))

export function Explore() {
  const { scope, view, place, cases, refused } = useWorkspace()
  const show = place.asked.get('show')
  if (cases.length && !scope && show) {
    const text = expressionIn(show)
    return (
      <>
        <h1>{text ?? show}</h1>
        {text === null && <p className="lede">The model has no entry of that name. A price is written with its schema, as in dual.balance. Pick another one on the left.</p>}
        {refused && <Problems error={refused} />}
        {text !== null && !refused && <p className="note">Reading the model…</p>}
        <Formula key={show} show={text ?? show} pick={(next) => go(link('explore', '', said(place.asked, 'show', [next])))} />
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
  const { setView, first } = useWorkspace()
  const moves = useMoves(scope, view)
  const { data, error, isPlaceholderData } = useTile(tileOf(view, scope))
  const origin = useOrigin(scope, view)
  const { entry } = scope
  const kind = kindOf(entry)
  const instead = (show: string) => setView({ ...view, show })
  const only = (dim: string, one: string) => moves.turn(view, keeping(scope, dim, scope.keep[dim]?.length === 1 && scope.keep[dim][0] === one ? scope.dims[dim]!.labels.map(String) : [one]))
  const alone = view.color && view.color !== 'scenario' && !stepping(view, scope, view.color).on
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
        <Pinning scope={scope} view={view} origin={origin} />
      </div>
      <Formula key={view.show} show={tileOf(view, scope).show!} pick={instead} />
      <div className="drawn-as">
        <Segment of={choices(view, scope).map((mark) => [mark, MARKS[mark]] as const)} on={view.mark!} pick={moves.draw} name="Draw as" />
        {(view.against ?? first) && (
          <button className="toggle" aria-pressed={view.against !== null} title="Draw how far each number is from that of this case" onClick={() => setView({ ...view, against: view.against ? null : first })}>
            Change from {view.against ?? first}
          </button>
        )}
        {moves.misfit && (
          <span className="note" role="status">
            {moves.misfit}
          </span>
        )}
      </div>
      <Columns scope={scope} view={view} moves={moves} />
      {error ? (
        <Problems error={error} />
      ) : data ? (
        <Whole of={data} what="This chart" className={isPlaceholderData ? 'waiting' : undefined}>
          <Drawing shown={data} labels={data.labels} pick={alone ? (one) => only(view.color!, one) : undefined} zoom={isPart(stepping(view, scope, view.x!).on) ? undefined : zoom} instead={instead} height={320} />
          <Alike shown={data} cases={scope.cases} />
          {origin.lines.length > 0 && (
            <p className="note">
              {origin.fit
                ? `The board also has ${origin.lines.length === 1 ? 'a line' : 'lines'} for ${listing(origin.lines)} over this, which an update keeps.`
                : `The board has ${origin.lines.length === 1 ? 'a line' : 'lines'} for ${listing(origin.lines)}, which cannot go over this chart as it is now. An update leaves that out.`}
            </p>
          )}
        </Whole>
      ) : (
        <p className="note">Reading the runs…</p>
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
  shown: Shown
  labels: Record<string, Row[string][]>
  pick?: (label: string) => void
  zoom?: (first: Cell, last: Cell) => void
  /** Draw another expression, where that is the one to look at. */
  instead?: (show: string) => void
  height?: number
  fills?: 'wanted' | 'least'
  as?: string
}

/** The rows of a tile as its chart or its table with, under it, what was done to them; or the problem it has. */
export function Drawing({ shown, labels, pick, zoom, instead, height, fills, as = shown.mark }: Drawable) {
  const tile = useMemo(() => ('problem' in shown ? shown : { ...shown, unit: shown.unit || inUnit(shown.measured) }), [shown])
  if ('problem' in tile) return <Problems error={tile.problem} />
  const { crossed = [] } = tile
  const said = [tile.said, ...crossed.map((line) => 'said' in line && line.said && `The line ${line.name}: ${line.said}`)].filter(Boolean).join(' ')
  const mind = [...(tile.mind ?? []), ...crossed.flatMap((line) => ('mind' in line ? line.mind.map((one) => `The line ${line.name}: ${one}`) : []))]
  return (
    <>
      {as === 'table' ? <Pivot tile={tile} table={tile} labels={labels} /> : <TileChart tile={tile} table={tile} labels={labels} pick={pick} zoom={zoom} height={height} fills={fills} />}
      {said && <p className="note said">{said}</p>}
      {mind.map((one) => (
        <p key={one} className="note mind">
          {one}
          {instead && tile.instead && one.includes(tile.instead) && (
            <button className="toggle" onClick={() => instead(tile.instead!)}>
              Draw that
            </button>
          )}
        </p>
      ))}
      {crossed.map((line) => 'problem' in line && <Problems key={line.name} error={line.problem} />)}
    </>
  )
}

/** Say that cases have the very same numbers, whose lines would lie on each other. */
function Alike({ shown, cases }: { shown: Shown; cases: string[] }) {
  if (!('rows' in shown) || shown.against || cases.length < 2 || !('scenario' in shown.columns)) return null
  const said = cases.map((name) => JSON.stringify(shown.rows.filter((row) => row.scenario === name).map((row) => JSON.stringify({ ...row, scenario: null })).sort()))
  const none = cases.filter((_, at) => said[at] === '[]')
  if (none.length) return <p className="note">{none.join(' and ')} {none.length === 1 ? 'has' : 'have'} no such entry.</p>
  return new Set(said).size === 1 ? <p className="note">{cases.join(' and ')} have the same numbers here.</p> : null
}

/** The tile of a board that the chart was opened from, if any, and whether the lines it has go over the chart as it is now. */
function useOrigin(scope: Scope, view: View) {
  const { place } = useWorkspace()
  const [board = '', at] = (place.asked.get('from') ?? '').split(':')
  const { data } = useDashboard(at ? board : '', new URLSearchParams())
  const tile = data?.tiles[Number(at)]
  const lines = tile?.lines ?? []
  const { data: drawn, error } = useTile(lines.length > 0 ? { ...tileOf(view, scope), lines } : null)
  return { board, at: Number(at), tile, lines: lines.map(nameOfLine), fit: !error && !(drawn && 'rows' in drawn && drawn.crossed?.some((line) => 'problem' in line)) }
}
const nameOfLine = (line: Tile['lines'][number]) => (typeof line === 'string' ? nameOf(line) : line.title || nameOf(line.show))

/** Keep the chart: in place of the tile it was opened from, on a board that is there, or on a new one. */
function Pinning({ scope, view, origin: { board, at, tile: from, fit } }: { scope: Scope; view: View; origin: ReturnType<typeof useOrigin> }) {
  const { project } = useWorkspace()
  const pin = usePin()
  const save = useSaveBoard()
  const title = (scope.entry.description || nameOf(view.show)) + (view.against ? `, change from ${view.against}` : '')
  /** Where the tile was that it takes the place of, and how it looked, if it is still the same kind of chart. */
  const looks = (like: Tile = BLANK) => ({
    place: like.place,
    lines: fit ? like.lines : [],
    ...(like.mark === tileOf(view, scope, '').mark && { axis: like.axis, order: like.order }),
    ...(like.duration?.toSorted().join() === tileOf(view, scope, '').duration?.toSorted().join() && { lasts: like.lasts }),
  })
  const tile = (filters: Parameters<typeof onBoard>[1], like?: Tile) =>
    onBoard({ ...tileOf(view, scope, like?.title ?? sentence(title)), ...looks(like), unit: scope.entry.unit === null ? (like?.unit ?? '') : '', description: like?.description ?? '' }, filters)
  const add = (name: string, index: number | null = null) =>
    pin.mutate({ name, at: index, of: (found) => tile(found.filters, index === null ? undefined : found.tiles[index]) }, { onSuccess: () => go(link('boards', name)) })
  const create = (words: string) => {
    const name = words.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '')
    const filters = [{ column: 'scenario', pick: 'many' as const }]
    save.mutate(
      { name, board: { digest: null, title: words, description: '', filters: { scenario: 'many' }, tiles: [{ was: null, tile: tile(filters) }] } },
      { onSuccess: () => go(link('boards', name)) },
    )
  }
  const error = pin.error ?? save.error
  return (
    <div className="act">
      {from?.show && (
        <button className="btn go" disabled={pin.isPending} onClick={() => add(board, at)}>
          Update “{from.title}”
        </button>
      )}
      <Menu button="Add to board" className="btn">
        {(close) => (
          <>
            {Object.entries(project.dashboards).map(([name, words]) => (
              <button key={name} onClick={() => (close(), add(name))}>
                {words}
              </button>
            ))}
            <form onSubmit={(event) => (event.preventDefault(), close(), create(String(new FormData(event.currentTarget).get('title')).trim()))}>
              <input name="title" required placeholder="A new board" aria-label="Title of a new board" />
              <button className="btn">Create</button>
            </form>
          </>
        )}
      </Menu>
      {error && <Problems error={error} />}
    </div>
  )
}

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

/** The key figures of the cases that are ticked, each beside how far it is from the first. */
export function Figures() {
  const { cases, known, figures } = useWorkspace()
  const rows = cases.map((name) => known.find((one) => one.name === name)?.figures).filter((row) => row != null)
  if (!figures || rows.length === 0) return null
  return (
    <section className="figures" aria-label="Key figures">
      <FigureTable table={{ columns: figures.columns, rows }} />
      <p className="note">{figures.note}</p>
    </section>
  )
}

/** A row a case, under the names *called* gives them and with what there is to say *about* each, and a column a figure. */
export function FigureTable({ table, called = {}, about }: { table: Table; called?: Record<string, string>; about?: (name: string) => string | undefined }) {
  const names = figuresIn(table)
  const [first] = table.rows
  const by = (name: string, row: Row) => (row !== first && typeof first![name] === 'number' && typeof row[name] === 'number' ? change(first![name], row[name]) : '')
  const moves = names.filter((name) => table.rows.some((row) => by(name, row) !== ''))
  return (
    <Grid head={['', ...names.map((name) => name.replaceAll('_', ' '))]} label="Key figures">
      {table.rows.map((row) => (
        <tr key={String(row.scenario)}>
          <th scope="row">
            {called[String(row.scenario)] ?? String(row.scenario)}
            {about && <small className="about">{about(String(row.scenario))}</small>}
          </th>
          {names.map((name) => (
            <td key={name}>
              <b>{typeof row[name] === 'number' ? short(row[name] + 0) : '–'}</b>
              {moves.includes(name) && <small className="by">{by(name, row)}</small>}
            </td>
          ))}
        </tr>
      ))}
    </Grid>
  )
}

/** The right side: what the entry is, its maths, and what it is made from and used by. */
export function Details() {
  const { scope, entries, to } = useWorkspace()
  const { data: project } = useProject()
  if (!scope) return null
  const { entry } = scope
  const kind = kindOf(entry)
  const used = entries.filter((one) => one.uses.includes(entry.table) && kindOf(one) !== 'terms').map((one) => one.table)
  const links = (some: string[]) => (
    <div className="links">
      {some.map((table) => (
        <a key={table} href={to(table)} title={entries.find((one) => one.table === table)?.description}>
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
      {entry.scenarios.length > 0 && entry.scenarios.length < Object.keys(project?.scenarios ?? {}).length && <p className="note">Only {entry.scenarios.join(' and ')} {entry.scenarios.length === 1 ? 'has' : 'have'} it.</p>}
      {entry.tex && (
        <>
          <h3>{kind === 'dual' || kind === 'terms' ? 'The rule' : kind === 'expression' || kind === 'maths' ? 'How it is worked out' : 'Its bounds'}</h3>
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
