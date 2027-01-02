import { useState } from 'react'

import { usePin, useSql, type Mark, type Table, type Tile } from './api'
import { TileChart } from './chart'
import { DataTable } from './DataTable'
import { AddToDashboard } from './Explore'
import { Problems, Snippet } from './parts'
import { go, link } from './place'
import { BLANK, KINDS, nameOf } from './view'
import { useWorkspace } from './workspace'

const FIRST = 'select * from cases'
const MARKS: Mark[] = ['table', 'bar', 'grouped', 'line', 'area', 'cells', 'map', 'sankey']
const CHANNELS = ['x', 'y', 'color', 'pattern', 'facet', 'to'] as const
const NONE: Tile = { ...BLANK, title: 'Your chart', view: 'your_view' }

/** What was typed outlives a visit to another tab, and a tile of a dashboard can be opened here. */
let typed = { sql: FIRST, tile: NONE }
export const keep = (next: typeof typed) => void (typed = next)

/** A query over the runs, for what one entry on its own cannot say, and the chart it could be. */
export function Sql() {
  const { project, entries } = useWorkspace()
  const [sql, setSql] = useState(typed.sql)
  const [tile, setTile] = useState(typed.tile)
  const query = useSql()
  const run = (next: { sql?: string; tile?: Tile }) => {
    typed = { sql: next.sql ?? sql, tile: next.tile ?? tile }
    setSql(typed.sql)
    setTile(typed.tile)
    query.mutate({ sql: typed.sql, tile: isComplete(typed.tile) ? typed.tile : null })
  }
  const { data, error } = query
  return (
    <>
      <h1>SQL</h1>
      <p className="lede">One select over every run, in DuckDB’s SQL, or the name of a view. It can change nothing.</p>
      <textarea
        aria-label="Query"
        spellCheck={false}
        rows={Math.max(4, sql.split('\n').length + 1)}
        value={sql}
        onChange={(event) => setSql(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) run({})
        }}
      />
      <div className="act">
        <button className="btn go" onClick={() => run({})} disabled={query.isPending}>
          {query.isPending ? 'Running…' : 'Run'}
        </button>
        <span className="note">or Ctrl+Enter</span>
      </div>
      <details open={!data}>
        <summary>Tables</summary>
        <dl className="facts">
          <Names title="views" names={project.views} pick={(name) => run({ sql: name, tile: NONE })} />
          <Names title="runs" names={['cases', 'records']} pick={(name) => run({ sql: `from ${name}`, tile: NONE })} />
          {Object.entries(KINDS).map(([schema, title]) => (
            <Names key={schema} title={title.toLowerCase()} names={entries.filter((one) => one.table.startsWith(`${schema}.`)).map((one) => nameOf(one.table))} pick={(name) => run({ sql: `from ${schema}.${name}`, tile: NONE })} />
          ))}
        </dl>
      </details>
      {error && <Problems error={error} />}
      {data && !error && (
        <section aria-label="Answer">
          <Build table={data} tile={tile} set={(next) => run({ tile: next })} />
          {data.problem ? (
            <Problems error={data.problem} />
          ) : isComplete(tile) ? (
            <TileChart tile={tile} table={data} labels={data.labels} />
          ) : (
            <DataTable table={data} caption="Rows" />
          )}
          {data.more && !data.problem && <p className="note">These are the first 1,000 rows. On the command line, `workbench query --json` returns them all.</p>}
          {!data.problem && <Keep sql={typed.sql} tile={tile} />}
        </section>
      )}
    </>
  )
}

/** Whether every column the mark needs is chosen, as the server asks of a tile in a file. */
const isComplete = (tile: Tile) => tile.mark !== 'table' && tile.x !== null && tile.y !== null && (tile.mark !== 'cells' || tile.color !== null) && (tile.mark !== 'sankey' || tile.to !== null)

function Names({ title, names, pick }: { title: string; names: string[]; pick: (name: string) => void }) {
  return (
    <>
      <dt>{title}</dt>
      <dd>
        {names.map((name) => (
          <button key={name} className="toggle" onClick={() => pick(name)}>
            <code>{name}</code>
          </button>
        ))}
      </dd>
    </>
  )
}

function Build({ table, tile, set }: { table: Table; tile: Tile; set: (tile: Tile) => void }) {
  return (
    <div className="act build">
      <label>
        <span className="note">draw as</span>
        <select aria-label="draw as" value={tile.mark} onChange={(event) => set({ ...tile, mark: event.target.value as Mark })}>
          {MARKS.map((mark) => (
            <option key={mark}>{mark}</option>
          ))}
        </select>
      </label>
      {tile.mark !== 'table' &&
        CHANNELS.map((channel) => (
          <label key={channel}>
            <span className="note">{channel}</span>
            <select aria-label={channel} value={tile[channel] ?? ''} onChange={(event) => set({ ...tile, [channel]: event.target.value || null })}>
              <option value="">–</option>
              {Object.keys(table.columns).map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
        ))}
    </div>
  )
}

/** A view goes on a dashboard from here. A query is a file first, because a dashboard names the view it draws. */
function Keep({ sql, tile }: { sql: string; tile: Tile }) {
  const { project } = useWorkspace()
  const pin = usePin()
  const view = project.views.find((name) => name === sql.trim())
  if (!view)
    return (
      <details>
        <summary>Put it on a dashboard</summary>
        <p className="note">Save the query as a view of the project. Then open the view here, and add it to a dashboard.</p>
        <Snippet file="views/your_view.sql" text={`${sql.trim()}\n`} />
      </details>
    )
  const chart = isComplete(tile) ? tile : { ...NONE }
  const title = view.charAt(0).toUpperCase() + view.slice(1).replaceAll('_', ' ')
  return (
    <div className="act">
      <AddToDashboard pick={(name) => pin.mutate({ name, tile: () => ({ ...chart, view, title }) }, { onSuccess: () => go(link('dashboards', name)) })} />
      {pin.error && <Problems error={pin.error} />}
    </div>
  )
}
