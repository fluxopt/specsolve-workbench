/** What every part of the page shares: the project, its cases and its model, and what the address says is chosen. */
import { createContext, use, useEffect, useMemo, useRef, type ReactNode } from 'react'

import { refresh, useCases, useDraftHere, useEntries, useExpression, useFigures, useJobs, useProject, useStatus, waiting } from './api'
import type { Cell, Dimension, Entry, Job, Listed, Project, Select, Status, Table } from './api'
import { Problems } from './parts'
import { DRAFT, go, link, said, usePlace, type Place } from './place'
import { arranged, asked, expressionIn, kindOf, named, settled, viewIn, withTerms, type Kept, type Scope, type View } from './view'

/** What the project can be asked for by itself, another selection that was solved, or an archive from elsewhere. */
export interface Case extends Omit<Listed, 'case'> {
  name: string
  /** Whether the project can be asked for it by itself: a label of what is compared, or the whole model. */
  own: boolean
  /** Whether its run is still the answer, or `null` until that is known. */
  state: Status['state'] | null
  problems: string[]
  /** The solve that is under way for it, or that failed. */
  job: Job | null
  /** Its key figures, by their column. */
  figures: Record<string, Cell> | null
}

/** Whether *of* has numbers to draw. */
export const isAnswered = (of: Case) => of.answered

interface Workspace {
  place: Place
  project: Project
  known: Case[]
  /** The cases that are ticked, all of them with an answer. */
  cases: string[]
  /** The case that others can be held against: the first that is ticked, or the first of all where that one is alone. */
  first: string | null
  /** Those of them that the reader ticked, and none where the page picked them. */
  chosen: string[]
  setCases: (cases: string[]) => void
  kept: Kept
  /** Keep a part of every quantity, and draw it as the view is. */
  setKept: (kept: Kept) => void
  entries: Entry[]
  dims: Record<string, Dimension>
  /** What the explorer is on, `null` before the model is read or where nothing is solved. */
  scope: Scope | null
  view: View | null
  /** Why the expression that the address asks for is no entry, or `null`. */
  refused: Error | null
  /** Draw *view*, of the cases and the labels there are, or of those of another scope. */
  setView: (view: View, of?: Scope) => void
  /** The address of another entry, with the cases and the labels as they are. */
  to: (table: string, cases?: string[]) => string
  figures: (Table & { note: string }) | null
  /** Tick the cases that a solve answers, once it has. */
  await: (job: Job) => void
}

/** How many cases are on a page before any is ticked. What was solved of a part of the model has to be. */
const FIRST = { boards: 8, other: 2 }

const Context = createContext<Workspace | null>(null)
export const useWorkspace = () => use(Context)!

const reading = <main className="alone note">Reading the project…</main>

/** The draft that the page is over is asked for before all else. So what an agent changes in it while the rest loads is seen to be a change. */
export function WorkspaceProvider({ children }: { children: ReactNode }) {
  // `isLoading` would be true again where a part of the page asks once more after a failure, and take that part away for it to ask again.
  const { isFetched } = useDraftHere()
  return DRAFT && !isFetched ? reading : <Read>{children}</Read>
}

function Read({ children }: { children: ReactNode }) {
  const place = usePlace()
  const project = useProject()
  const entries = useEntries()
  const { data: listed = [] } = useCases()
  const { data: states } = useStatus()
  const { data: jobs = [] } = useJobs()
  const { data: figures = null } = useFigures()
  const expression = useExpression(expressionIn(place.asked.get('show')))

  const known = useMemo(() => casesOf(project.data?.by ?? '', listed, states ?? [], jobs, figures), [project.data, listed, states, jobs, figures])
  const answered = known.filter(isAnswered).map((one) => one.name)
  const wanted = place.asked.getAll('case')
  const chosen = answered.filter((name) => wanted.includes(name))
  const whole = known.filter((one) => isAnswered(one) && (one.own || one.given)).map((one) => one.name)
  const cases = chosen.length ? chosen : (whole.length ? whole : answered).slice(0, place.tab === 'boards' ? FIRST.boards : FIRST.other)
  const setCases = (some: string[]) => go(link(place.tab, place.name, said(place.asked, 'case', some)))

  const awaited = useRef(new Set<number>())
  const open = jobs.filter(waiting).length
  const before = useRef(0)
  useEffect(() => {
    if (open < before.current) void refresh()
    before.current = open
  }, [open])
  useEffect(() => {
    const here = jobs.filter((job) => awaited.current.has(job.id) && job.run !== null).map((job) => [job.id, known.filter((one) => isAnswered(one) && one.run!.split('/')[0] === job.run)] as const)
    if (here.every(([, some]) => some.length === 0)) return
    for (const [job, some] of here) if (some.length > 0) awaited.current.delete(job)
    if (!['explore', 'boards'].includes(place.tab)) return
    setCases([...new Set([...cases, ...here.flatMap(([, some]) => some.map((one) => one.name)).slice(0, FIRST.boards)])])
  })

  if (project.error) return <Failed error={project.error} />
  if (entries.error) return <Failed error={entries.error} />
  if (!project.data || !entries.data) return reading

  const wants = viewIn(place.asked)
  const entry = wants.view ? (expression.data ?? named(entries.data.entries, wants.view.show)) : richest(entries.data.entries)
  const dims = withTerms(Object.fromEntries(entries.data.dimensions.map((dim) => [dim.name, dim])), entry)
  const against = answered.find((name) => name === wants.view?.against && cases.some((one) => one !== name)) ?? null
  const scope = entry && cases.length ? { entry, dims, by: project.data.by, cases: cases.filter((name) => name !== against), ...wants.kept } : null
  const view = scope && viewed(wants.view, against, scope)
  const show = (next: View | null, kept: Kept, some = chosen) => {
    const from = place.asked.get('from')
    go(link('explore', '', { ...asked(next, kept, some), ...(from && { from }) }))
  }
  const workspace: Workspace = {
    place, project: project.data, known, cases, first: cases.length > 1 ? cases[0]! : (answered.find((name) => name !== cases[0]) ?? null), chosen, setCases, entries: entries.data.entries, dims, scope, view, refused: expression.error, figures,
    kept: wants.kept,
    setKept: (kept) => show(view, kept),
    setView: (next, of = scope!) => show(next, { keep: of.keep, range: of.range }, of.cases === scope!.cases ? chosen : [...of.cases, ...cases.filter((name) => name === against)]),
    to: (table, some = chosen) =>
      link('explore', '', asked({ show: table, mark: null, x: null, color: null, facet: null, sorted: [], at: view?.at ?? {}, over: {}, every: {}, against }, wants.kept, some)),
    await: (job) => void awaited.current.add(job.id),
  } // prettier-ignore
  return <Context value={workspace}>{children}</Context>
}

const Failed = ({ error }: { error: Error }) => (
  <main className="alone">
    <Problems error={error} />
  </main>
)

/** The entry to start on: of the decisions, the one with the most to see. */
const richest = (entries: Entry[]) =>
  entries.filter((one) => kindOf(one) === 'primal').toSorted((a, b) => b.dims.length - a.dims.length)[0] ?? entries[0]

/** The view the address asks for, or the usual one for its entry, held at the labels and against the case that were held before. */
function viewed(chosen: View | null, against: string | null, scope: Scope): View {
  if (chosen?.x) return settled({ ...chosen, show: scope.entry.table, against }, scope)
  const usual = arranged(scope)
  const at = Object.fromEntries(Object.entries(chosen?.at ?? {}).filter(([dim]) => dim in usual.at))
  return settled({ ...usual, at: { ...usual.at, ...at }, against }, scope)
}

/** What *select* says of every dimension but *by*, as one text for the same. */
const beside = (select: Select, by: string) => JSON.stringify(Object.entries(select).filter(([dim]) => dim !== by).toSorted(([a], [b]) => a.localeCompare(b)))

/** Whether a solve of *select* answers *one*. */
const answers = (select: Select, one: Listed, by: string) => !one.given && beside(select, by) === beside(one.select, by) && (one.label === null || (select[by] ?? [one.label]).includes(one.label))

/** Every case there is, in the order of the server, and after them what is being solved and is no case yet. */
function casesOf(by: string, listed: Listed[], states: Status[], jobs: Job[], figures: Table | null): Case[] {
  const unread = states.filter((one) => !listed.some((other) => other.case === one.case))
  const open = (job: Job | undefined) => (job && (waiting(job) || job.state === 'failed') ? job : null)
  const known = [...listed, ...unread].map(({ case: name, ...one }) => {
    const { state = null, problems = [] } = states.find((other) => other.case === name) ?? {}
    const job = open(jobs.find((job) => answers(job.select, { case: name, ...one }, by)))
    return { ...one, name, own: !one.given && beside(one.select, by) === '[]', state, problems, job, figures: figures?.rows.find((row) => row[by] === name) ?? null }
  })
  const others = jobs.filter((job, at) => open(job) && !known.some((one) => one.job === job) && jobs.findIndex(({ label }) => label === job.label) === at)
  const none = { run: null, label: null, status: null, answered: false, conflict: null, together: 1, at: null, given: false, own: false, state: null, problems: [], figures: null }
  return [...known, ...others.map((job) => ({ ...none, name: job.label, select: job.select, job }))]
}

/** Whether what *other* asks for is all in *one*. */
const covers = (one: Select, other: Select) => Object.entries(one).every(([dim, labels]) => other[dim]?.every((label) => labels.includes(label)))
/** What to solve for *cases*: what each was asked by, and nothing twice. */
export const asking = (cases: Case[]) =>
  cases.reduce<Select[]>((found, { select }) => (found.some((one) => covers(one, select)) ? found : [...found.filter((one) => !covers(select, one)), select]), [])
/** The cases of the project that have no answer to what its files ask now. */
export const unsolved = (known: Case[]) => known.filter((one) => one.own && !one.job && (one.state === 'changed' || one.state === 'unsolved'))

/** The names of the key figures: every number of the view that has them. */
export const figuresIn = (table: Table | null) => Object.entries(table?.columns ?? {}).filter(([, kind]) => kind === 'number').map(([name]) => name)
