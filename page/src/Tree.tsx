/** The left side: the cases, and all that the model is made of. A click shows it, a tick compares it. */
import { Fragment, use, useState } from 'react'

import { useCancel, useSolve, type Dimension, type Entry } from './api'
import { CaseDialog } from './Case'
import { huesOf, painted, ProjectContext } from './chart'
import { label, short } from './format'
import { Mark, toggled } from './parts'
import { SolveDialog } from './Solve'
import { KINDS, kindOf, nameOf, type ViewMark } from './view'
import { figuresIn, selectsOf, unsolved, useWorkspace, type Case } from './workspace'

/** A dimension with more labels than this is a scale, and is cut on the chart. */
const LISTED = 12

/** The tree, cut to what *find* is in. *done* says that something was opened from it. */
export function Tree({ find, done }: { find: string; done: () => void }) {
  const { allCases, entries, dims, place } = useWorkspace()
  const hit = (...texts: string[]) => texts.some((text) => text.toLowerCase().includes(find.trim().toLowerCase()))
  const cases = allCases.filter((one) => hit(one.name))
  const groups = Object.entries(KINDS).map(([kind, title]) => [title, entries.filter((one) => kindOf(one) === kind && hit(nameOf(one.table), one.description))] as const)
  const dimensions = Object.values(dims).filter((dim) => hit(dim.name, ...dim.labels.map(String)))
  const none = cases.length + dimensions.length === 0 && groups.every(([, some]) => some.length === 0)
  return (
    <>
      {none && <p className="note">Nothing has that in its name.</p>}
      <Cases cases={cases} all={find === ''} />
      {groups.map(([title, some]) => some.length > 0 && <Entries key={title} title={title} entries={some} done={done} />)}
      {place.tab === 'explore' && dimensions.length > 0 && <Dimensions dimensions={dimensions} />}
    </>
  )
}

function Cases({ cases, all }: { cases: Case[]; all: boolean }) {
  const { cases: ticked, setCases, allCases, project } = useWorkspace()
  const answered = allCases.filter((one) => one.answered).map((one) => one.name)
  const [solving, setSolving] = useState(false)
  const groups = [['', cases.filter((one) => one.own)], ['Parts', cases.filter((one) => !one.own && !one.imported)], ['Imported', cases.filter((one) => one.imported)]] as const
  if (cases.length === 0 && !all) return null
  return (
    <section aria-label="Cases">
      <h2>
        Cases
        <span>
          {ticked.length > 1 && <button aria-label="Tick one case" onClick={() => setCases(ticked.slice(0, 1))}>One</button>}
          {ticked.length < answered.length && <button aria-label="Tick every case" onClick={() => setCases(answered)}>All</button>}
          {project.solves && <button onClick={() => setSolving(true)}>Solve…</button>}
        </span>
      </h2>
      {groups.map(([title, some]) => (
        <Fragment key={title}>
          {title && some.length > 0 && some.length < cases.length && <h2>{title}</h2>}
          {some.map((one) => (
            <CaseRow key={one.name} of={one} />
          ))}
        </Fragment>
      ))}
      {solving && <SolveDialog close={() => setSolving(false)} />}
    </section>
  )
}

function CaseRow({ of }: { of: Case }) {
  const { cases, setCases, figures } = useWorkspace()
  const [open, setOpen] = useState(false)
  const cancel = useCancel()
  const [first] = figuresIn(figures)
  const figure = first === undefined ? null : of.figures?.[first]
  const ticked = cases.includes(of.name)
  return (
    <div className="row">
      <button className="tick" aria-pressed={ticked} aria-label={`Compare ${of.name}`} disabled={!of.answered || (ticked && cases.length === 1)} onClick={() => setCases(toggled(cases, of.name))}>
        {ticked ? '✓' : ''}
      </button>
      <button className="item" title={of.name} onClick={() => (of.answered ? setCases([of.name]) : setOpen(true))}>
        <span className="grow">{of.name}</span>
        <Mark of={of} />
        {typeof figure === 'number' && <small title={first}>{short(figure)}</small>}
      </button>
      {of.job && of.job.state !== 'failed' ? (
        <button className="more" aria-label={`Cancel ${of.name}`} title="Cancel" onClick={() => cancel.mutate(of.job!.id)}>
          ✕
        </button>
      ) : (
        <button className="more" aria-label={`About ${of.name}`} title="What it is, and how it stands" onClick={() => setOpen(true)}>
          ⋯
        </button>
      )}
      {open && <CaseDialog of={of} close={() => setOpen(false)} />}
    </div>
  )
}

function Entries({ title, entries, done }: { title: string; entries: Entry[]; done: () => void }) {
  const { place, view, linkTo } = useWorkspace()
  return (
    <section aria-label={title}>
      <h2>{title}</h2>
      {entries.map((one) => (
        <a key={one.table} className="item" href={linkTo(one.table)} aria-current={place.tab === 'explore' && view?.show === one.table ? 'page' : undefined} title={one.description} onClick={done}>
          <code>{nameOf(one.table)}</code>
          <small className="grow">{one.description}</small>
        </a>
      ))}
    </section>
  )
}

/** What has another use for the place of a colour. */
const UNPAINTED: ViewMark[] = ['cells', 'flows', 'sankey']

/** The dimensions, whose labels cut every chart of the explorer at once. */
function Dimensions({ dimensions }: { dimensions: Dimension[] }) {
  const { kept: { keep, range }, setKept, view, scope } = useWorkspace()
  const { colors } = use(ProjectContext)
  const some = Object.values(keep).some((labels) => labels.length) || Object.keys(range).length > 0
  return (
    <section aria-label="Dimensions">
      <h2>
        Dimensions
        {some && <button onClick={() => setKept({ keep: {}, range: {} })}>Show all</button>}
      </h2>
      {dimensions.map((dim) => {
        const labels = dim.labels.map(String)
        const colour = painted(labels, huesOf(dim.name, colors, scope?.entry.terms))
        const listed = labels.length <= LISTED
        const kept = keep[dim.name] ?? []
        const pick = (one: string) => {
          const next = toggled(kept, one)
          setKept({ range, keep: { ...keep, [dim.name]: next.length === labels.length ? [] : next } })
        }
        return (
          <div key={dim.name}>
            <div className="item" title={dim.description}>
              <span className="grow">{dim.name}</span>
              {!listed && <small>{range[dim.name] ? range[dim.name]!.map((one) => label(one)).join(' to ') : `${labels.length.toLocaleString('en')} labels`}</small>}
            </div>
            {listed && (
              <div className="labels">
                {labels.map((one) => (
                  <button key={one} className={kept.length && !kept.includes(one) ? 'item faded' : 'item'} aria-pressed={kept.includes(one)} onClick={() => pick(one)}>
                    {view?.color === dim.name && !UNPAINTED.includes(view.mark!) && <span className="dot" style={{ background: colour(one) }} />}
                    <span className="grow">{label(one)}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )
      })}
    </section>
  )
}

/** Solve every case whose files ask something that has no answer yet. */
export function SolveAll() {
  const { allCases } = useWorkspace()
  const solve = useSolve()
  const open = unsolved(allCases)
  if (open.length === 0) return null
  return (
    <button className="btn go" disabled={solve.isPending} onClick={() => solve.mutate(selectsOf(open))}>
      Solve {open.length === 1 ? open[0]!.name : `${open.length} cases`}
    </button>
  )
}
