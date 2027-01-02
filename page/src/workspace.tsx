/** What every part of the page shares: the project, its cases and its model, and what the address says is chosen. */
import { createContext, use, useEffect, useMemo, useRef, type ReactNode } from 'react'

import { refresh, useCases, useDraft, useEntries, useExpression, useFigures, useJobs, useProject, useStatus, waiting } from './api'
import type { Cell, Dimension, Entry, Job, ListedCase, Project, Select, Status, Table } from './api'
import { Problems } from './parts'
import { DRAFT, go, link, usePlace, withParam, type Place } from './place'
import { arranged, entryOf, expressionIn, kindOf, paramsOf, settled, viewIn, withTerms, type Kept, type Scope, type View } from './view'

/** A case of the project, another selection that was solved, or an imported archive. */
export interface Case extends Omit<ListedCase, 'case'> {
  name: string
  /** Whether it is a case of the project: a label of the compared dimension, or the whole model. */
  own: boolean
  /** Whether its run is still the answer, or `null` until that is known. */
  state: Status['state'] | null
  problems: string[]
  /** The solve that is under way for it, or that failed. */
  job: Job | null
  /** Its key figures, by their column. */
  figures: Record<string, Cell> | null
}

interface Workspace {
  place: Place
  project: Project
  allCases: Case[]
  /** The names of those on the page, all of them with an answer. */
  cases: string[]
  /** The case that others are compared with: the first on the page, or the first of all where that one is alone. */
  reference: string | null
  /** Those of *cases* that the reader ticked, and none where the page picked them. */
  ticked: string[]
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
  error: Error | null
  /** Draw *view*, of the cases and the labels there are, or of those of another scope. */
  setView: (view: View, of?: Scope) => void
  /** The address of another entry, with the cases and the labels as they are. */
  linkTo: (table: string, cases?: string[]) => string
  figures: (Table & { note: string }) | null
  /** Tick the cases that a solve answers, once it has. */
  await: (job: Job) => void
}

/** How many cases are on a page before any is ticked. What was solved of a part of the model has to be. */
const FIRST = { dashboards: 8, other: 2 }

const Context = createContext<Workspace | null>(null)
export const useWorkspace = () => use(Context)!

const reading = <main className="alone note">Reading the project…</main>

/** The draft that the page is over is asked for before all else. So what an agent changes in it while the rest loads is seen to be a change. */
export function WorkspaceProvider({ children }: { children: ReactNode }) {
  // `isLoading` would be true again where a part of the page asks once more after a failure, and take that part away for it to ask again.
  const { isFetched } = useDraft()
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
  const expression = useExpression(expressionIn(place.params.get('show')))

  const allCases = useMemo(() => casesOf(project.data?.compared ?? '', listed, states ?? [], jobs, figures), [project.data, listed, states, jobs, figures])
  const answered = allCases.filter((one) => one.answered).map((one) => one.name)
  const wanted = place.params.getAll('case')
  const ticked = answered.filter((name) => wanted.includes(name))
  const first = allCases.filter((one) => one.answered && (one.own || one.imported)).map((one) => one.name)
  const cases = ticked.length ? ticked : (first.length ? first : answered).slice(0, place.tab === 'dashboards' ? FIRST.dashboards : FIRST.other)
  const setCases = (some: string[]) => go(link(place.tab, place.name, withParam(place.params, 'case', some)))

  const awaited = useRef(new Set<number>())
  const open = jobs.filter(waiting).length
  const before = useRef(0)
  useEffect(() => {
    if (open < before.current) void refresh()
    before.current = open
  }, [open])
  useEffect(() => {
    const here = jobs.filter((job) => awaited.current.has(job.id) && job.run !== null).map((job) => [job.id, allCases.filter((one) => one.answered && one.run!.split('/')[0] === job.run)] as const)
    if (here.every(([, some]) => some.length === 0)) return
    for (const [job, some] of here) if (some.length > 0) awaited.current.delete(job)
    if (!['explore', 'dashboards'].includes(place.tab)) return
    setCases([...new Set([...cases, ...here.flatMap(([, some]) => some.map((one) => one.name)).slice(0, FIRST.dashboards)])])
  })

  if (project.error) return <Failed error={project.error} />
  if (entries.error) return <Failed error={entries.error} />
  if (!project.data || !entries.data) return reading

  const wants = viewIn(place.params)
  const entry = wants.view ? (expression.data ?? entryOf(entries.data.entries, wants.view.show)) : richest(entries.data.entries)
  const dims = withTerms(Object.fromEntries(entries.data.dimensions.map((dim) => [dim.name, dim])), entry)
  const against = answered.find((name) => name === wants.view?.against && cases.some((one) => one !== name)) ?? null
  const scope = entry && cases.length ? { entry, dims, compared: project.data.compared, cases: cases.filter((name) => name !== against), ...wants.kept } : null
  const view = scope && viewed(wants.view, against, scope)
  const show = (next: View | null, kept: Kept, some = ticked) => {
    const from = place.params.get('from')
    go(link('explore', '', { ...paramsOf(next, kept, some), ...(from && { from }) }))
  }
  const workspace: Workspace = {
    place, project: project.data, allCases, cases, reference: cases.length > 1 ? cases[0]! : (answered.find((name) => name !== cases[0]) ?? null), ticked, setCases, entries: entries.data.entries, dims, scope, view, error: expression.error, figures,
    kept: wants.kept,
    setKept: (kept) => show(view, kept),
    setView: (next, of = scope!) => show(next, { keep: of.keep, range: of.range }, of.cases === scope!.cases ? ticked : [...of.cases, ...cases.filter((name) => name === against)]),
    linkTo: (table, some = ticked) =>
      link('explore', '', paramsOf({ show: table, mark: null, x: null, color: null, pattern: null, facet: null, sorted: [], at: view?.at ?? {}, over: {}, every: {}, against }, wants.kept, some)),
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

/** The view the address asks for, or the usual one for its entry, at the labels and against the case that were there before. */
function viewed(chosen: View | null, against: string | null, scope: Scope): View {
  if (chosen?.x) return settled({ ...chosen, show: scope.entry.table, against }, scope)
  const usual = arranged(scope)
  const at = Object.fromEntries(Object.entries(chosen?.at ?? {}).filter(([dim]) => dim in usual.at))
  return settled({ ...usual, at: { ...usual.at, ...at }, against }, scope)
}

/** What *select* says of every dimension but the *compared* one, as one text for the same. */
const others = (select: Select, compared: string) => JSON.stringify(Object.entries(select).filter(([dim]) => dim !== compared).toSorted(([a], [b]) => a.localeCompare(b)))

/** Whether a solve of *select* answers *one*. */
const answers = (select: Select, one: ListedCase, compared: string) =>
  !one.imported && others(select, compared) === others(one.select, compared) && (one.label === null || (select[compared] ?? [one.label]).includes(one.label))

/** Every case there is, in the order of the server, and after them what is being solved and is no case yet. */
function casesOf(compared: string, listed: ListedCase[], states: Status[], jobs: Job[], figures: Table | null): Case[] {
  const unread = states.filter((one) => !listed.some((other) => other.case === one.case))
  const open = (job: Job | undefined) => (job && (waiting(job) || job.state === 'failed') ? job : null)
  const known = [...listed, ...unread].map(({ case: name, ...one }) => {
    const { state = null, problems = [] } = states.find((other) => other.case === name) ?? {}
    const job = open(jobs.find((job) => answers(job.select, { case: name, ...one }, compared)))
    return { ...one, name, own: !one.imported && others(one.select, compared) === '[]', state, problems, job, figures: figures?.rows.find((row) => row[compared] === name) ?? null }
  })
  const solving = jobs.filter((job, at) => open(job) && !known.some((one) => one.job === job) && jobs.findIndex(({ label }) => label === job.label) === at)
  const none = { run: null, label: null, status: null, answered: false, conflict: null, together: 1, at: null, imported: false, own: false, state: null, problems: [], figures: null }
  return [...known, ...solving.map((job) => ({ ...none, name: job.label, select: job.select, job }))]
}

/** Whether what *other* asks for is all in *one*. */
const covers = (one: Select, other: Select) => Object.entries(one).every(([dim, labels]) => other[dim]?.every((label) => labels.includes(label)))
/** What to solve for *cases*: what each was asked by, and nothing twice. */
export const selectsOf = (cases: Case[]) =>
  cases.reduce<Select[]>((found, { select }) => (found.some((one) => covers(one, select)) ? found : [...found.filter((one) => !covers(select, one)), select]), [])
/** The cases of the project that have no answer to what its files ask now. */
export const unsolved = (cases: Case[]) => cases.filter((one) => one.own && !one.job && (one.state === 'changed' || one.state === 'unsolved'))

/** The key figures of the cases on the page, by the order of the cases, or `null` where there are none. */
export function useFigureRows(): (Table & { note: string }) | null {
  const { allCases, cases, figures } = useWorkspace()
  const rows = cases.map((name) => allCases.find((one) => one.name === name)?.figures).filter((row) => row != null)
  return figures && rows.length > 0 ? { ...figures, rows } : null
}

/** The names of the key figures: every number of the view that has them. */
export const figuresIn = (table: Table | null) => Object.entries(table?.columns ?? {}).filter(([, kind]) => kind === 'number').map(([name]) => name)
