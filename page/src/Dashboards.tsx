/** The dashboards of the project: charts side by side, each a few lines of a file that this page can rewrite. */
import { useEffect, useMemo, useState } from 'react'

import { dashboardFile, editedTile, newId, savedFilters, useDashboard, useSaveDashboard, useSolve, type DashboardEdit, type EditedDashboard, type Filter, type SavedDashboard, type Tile } from './api'
import { redone, stepped, undone, useEdit } from './edits'
import { Unsolved } from './Explore'
import { label } from './format'
import { Loading, Menu, Pick, toggled, Unsaved } from './parts'
import { go, link, withParam } from './place'
import { printPage } from './save'
import { Tiles } from './Tiles'
import { BLANK } from './view'
import { selectsOf, useWorkspace } from './workspace'

export function Dashboards() {
  const { place, project, cases, ticked } = useWorkspace()
  const name = place.name || Object.keys(project.dashboards)[0]!
  if (cases.length === 0) return <Unsolved />
  return (
    <>
      <nav className="dashboards" aria-label="Dashboards">
        {Object.entries(project.dashboards).map(([one, title]) => (
          <a key={one} href={link('dashboards', one, { case: ticked })} aria-current={one === name ? 'page' : undefined}>
            {title}
          </a>
        ))}
      </nav>
      <Dashboard key={name} name={name} />
    </>
  )
}

function Dashboard({ name }: { name: string }) {
  const { place, cases, project: { compared } } = useWorkspace()
  const chosen = new URLSearchParams([...place.params].filter(([column]) => column !== 'case'))
  const some = chosen.getAll(compared).filter((name) => cases.includes(name))
  const { data, error, isPlaceholderData } = useDashboard(name, withParam(chosen, compared, some.length ? some : cases))
  const [unsaved, change] = useEdit<DashboardEdit>(dashboardFile(name))
  const [added, setAdded] = useState<string | null>(null)
  const save = useSaveDashboard()
  const read = useMemo(() => data && { title: data.title, description: data.description, tiles: data.tiles.map(editedTile) }, [data])
  const fits = unsaved?.digest === data?.digest
  const current: DashboardEdit | null = unsaved && fits ? unsaved : data && read ? { digest: data.digest, past: [], now: read, next: [], of: null } : null
  useUndo(() => current?.past.length && change(undone(current)), () => current?.next.length && change(redone(current)))
  if (error || !data || !current) return <Loading error={error}>Reading the runs…</Loading>
  const { now } = current
  const edit = (next: Partial<EditedDashboard>, of: string | null = null) => change(stepped(current, { ...now, ...next }, of))
  const add = (tile: Partial<Tile>) => {
    const id = newId()
    setAdded(id)
    edit({ tiles: [...now.tiles, { id, was: null, drawn: null, tile: { ...BLANK, ...tile } }] }, `text of ${id}`)
  }
  const file: SavedDashboard = { digest: current.digest, title: now.title, description: now.description, ...savedFilters(data), tiles: now.tiles.map(({ was, tile }) => ({ was, tile })) }
  const keep = () => save.mutate({ name, dashboard: file }, { onSuccess: () => change(null) })
  return (
    <div className="dashboard">
      <div className="head">
        <div className="grow">
          <h1>
            <input className="title" aria-label="Title of the dashboard" value={now.title} onChange={(event) => edit({ title: event.target.value }, 'title')} />
          </h1>
          <textarea className="lede" rows={1} aria-label="Description of the dashboard" placeholder="What this dashboard is for" value={now.description} onChange={(event) => edit({ description: event.target.value }, 'description')} />
        </div>
        {current.past.length + current.next.length > 0 && (
          <>
            <button className="btn" disabled={!current.past.length} onClick={() => change(undone(current))}>
              Undo
            </button>
            <button className="btn" disabled={!current.next.length} onClick={() => change(redone(current))}>
              Redo
            </button>
          </>
        )}
        <Menu button="Add" className="btn">
          {(close) => (
            <>
              <button onClick={() => (close(), go(link('explore', '', { case: cases })))}>A chart…</button>
              <button onClick={() => (close(), add({ text: '' }))}>Text</button>
              <button onClick={() => (close(), add({ title: 'Key figures', summary: 'figures' }))}>Key figures</button>
              <button onClick={() => (close(), add({ title: 'What makes the difference', summary: 'differences' }))}>What makes the difference</button>
            </>
          )}
        </Menu>
        <Menu button="⋯" className="btn" name="More for this dashboard">
          {(close) => <button onClick={() => (close(), printPage(now.title, document.querySelector('.dashboard')!))}>Print, or save as PDF</button>}
        </Menu>
      </div>
      <Filters filters={data.filters} />
      <div className={isPlaceholderData ? 'waiting' : undefined}>
        <Tiles tiles={now.tiles} dashboard={data} file={file} name={name} added={added} edit={(tiles, of) => edit({ tiles }, of)} />
      </div>
      {unsaved && unsaved.past.length > 0 && <Unsaved file={dashboardFile(name)} fits={fits} save={save} keep={keep} discard={() => change(null)} />}
    </div>
  )
}

/** Ctrl+Z and Ctrl+Shift+Z, or as a Mac has them. In a field they are of the letters typed there, as everywhere. */
function useUndo(undo: () => void, redo: () => void) {
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.altKey || (event.target as Element).closest('input, textarea')) return
      const key = event.key.toLowerCase()
      if (key !== 'z' && key !== 'y') return
      event.preventDefault()
      if (key === 'y' || event.shiftKey) redo()
      else undo()
    }
    document.addEventListener('keydown', press)
    return () => document.removeEventListener('keydown', press)
  })
}

/** What filters the dashboard. Which cases there are is ticked on the left, so of a dashboard of one, only which of them. */
function Filters({ filters }: { filters: Filter[] }) {
  const { place, cases, project: { compared } } = useWorkspace()
  const shown = filters.flatMap((filter) => {
    if (filter.column !== compared) return filter
    return filter.pick === 'one' && cases.length > 1 ? { ...filter, options: filter.options.filter((name) => cases.includes(String(name))) } : []
  })
  if (shown.length === 0) return null
  const pick = (filter: Filter, some: string[], quietly = false) =>
    go(link(place.tab, place.name, withParam(place.params, filter.column, some.length < filter.options.length ? some : [])), quietly)
  return (
    <div className="held filters">
      {shown.map((filter) => {
        const options = filter.options.map(String)
        const chosen = filter.chosen.map(String)
        if (filter.pick === 'one') return <Pick key={filter.column} name={filter.column} of={options} on={chosen[0]!} pick={(one, sliding) => pick(filter, [one], sliding)} />
        return (
          <div key={filter.column} className="pick" role="group" aria-label={filter.column}>
            <span className="note">{filter.column}</span>
            {filter.options.map((option) => (
              <button key={String(option)} className="toggle" aria-pressed={chosen.includes(String(option))} onClick={() => pick(filter, toggled(chosen, String(option)))}>
                {label(option)}
              </button>
            ))}
          </div>
        )
      })}
    </div>
  )
}

/** The cases on screen whose files have changed since the run that is drawn. */
export function Stale() {
  const { allCases, cases } = useWorkspace()
  const solve = useSolve()
  const changed = allCases.filter((one) => cases.includes(one.name) && one.state === 'changed' && !one.job)
  const names = changed.map((one) => one.name)
  if (names.length === 0) return null
  return (
    <div className="notice">
      <span className="grow">
        <b>{names.length > 3 ? `${names.length} cases` : names.join(', ')}</b> changed since {names.length === 1 ? 'it was' : 'they were'} solved. The page draws the old run.
      </span>
      <button className="btn" onClick={() => solve.mutate(selectsOf(changed))}>
        Solve again
      </button>
    </div>
  )
}
