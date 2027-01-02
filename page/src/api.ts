/** What the server answers, and the hooks that ask it. `serve.py` is the other half of every type here. */
import { QueryClient, useMutation, useQuery, type QueryKey, type UseQueryOptions } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'

import { edits, type SteppedEdit, type Edit } from './edits'
import { known } from './key'
import { DRAFT, HOME, LIST, TOP } from './place'
import { BLANK } from './view'

export type Cell = string | number | boolean | null
export type Row = Record<string, Cell>
export type Kind = 'number' | 'time' | 'text'
export interface Table {
  columns: Record<string, Kind>
  rows: Row[]
}

export interface Project {
  name: string
  /** The compared dimension, each label of which is a case, or `run`. */
  compared: string
  /** Whether it has a model to solve, and is no folder of archives alone. */
  solves: boolean
  views: string[]
  dashboards: Record<string, string>
  /** The case that the others are compared with, if the project names one. */
  reference: string | null
  /** What `colors.yaml` has of each column that is in it: the colour of labels by their name, and the scale of the others. */
  colored: Record<string, { named: Record<string, string>; scale: string | null }>
}
/** What the server answers once `colors.yaml` says something else: that, and the colours of each column that has other ones now. */
type Recolored = Pick<Project, 'colored'> & { colors: Record<string, Colours> }

/** The labels to solve of each dimension that is not solved whole. */
export type Select = Record<string, string[]>
/** A case: a run, or what a run has at one label of the compared dimension. */
export interface ListedCase {
  case: string
  /** The run it is from, as every question to the server takes it, or `null` before it is solved. */
  run: string | null
  /** Its label of the compared dimension, or `null` where all of a run is the case. */
  label: string | null
  /** What was asked, or what would have to be. */
  select: Select
  status: string | null
  /** Whether it has a solution, as one that was stopped early may have too. */
  answered: boolean
  /** The constraints and bounds that exclude a solution. */
  conflict: string | null
  /** How many labels were solved as one with it, itself included. */
  together: number
  at: string | null
  /** Whether its archive was not solved here. */
  imported: boolean
}
export type Status = ListedCase & { state: 'current' | 'changed' | 'unsolved' | 'imported' | 'refused'; problems?: string[] }
/** What a solve goes along, as `EachLabel` or `EachWindow` of specsolve writes it. */
export interface Axis {
  each: 'label' | 'window'
  dim: string
  horizon?: number | number[]
  lookahead?: number
  /** The variable that each parameter is taken from, in the solve before. */
  carry?: Record<string, string>
  key_name?: string
}
/** The arguments of a solve beside the spec and its sources, by the names that specsolve has for them. */
export interface Arguments {
  over: Axis | null
  solver_name: string
  solver_options: Record<string, unknown> | null
  start: 'previous' | null
}
/** A dimension that a solve can be of a part of, or go along. */
export interface SolvedDimension {
  name: string
  /** Its labels, in order. */
  labels: string[]
  ordered: boolean
  /** Whether no two of its labels are tied, so that some of them have the answers that they have among all. */
  independent: boolean
  /** Whether its labels are few enough for a solve of each. */
  few: boolean
  /** Why it cannot be solved window by window. */
  tied: string | null
  /** How many labels a window has to look ahead at least. */
  ahead: number
  /** The variables that each parameter can be taken from in the solve before. */
  carries: Record<string, string[]>
}
export interface Solving {
  digest: string | null
  arguments: Arguments
  dimensions: SolvedDimension[]
}
export interface Job {
  id: number
  select: Select
  label: string
  state: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  run: string | null
  error: string | null
  started: string | null
  ended: string | null
}

/** One entry of the spec, by the table a query finds its values in, as `primal.p`. */
export interface Entry {
  table: string
  dims: string[]
  description: string
  tex: string | null
  uses: string[]
  file: string | null
  text: string | null
  /** The models that have it, where that is not all of them. */
  only: string[]
  /** Whether all cases that were solved together share it, because it does not have the compared dimension. */
  is_shared: boolean
  /** How it is aggregated over each dimension, and why, where its math says so. */
  usual: Record<string, { aggregation: Aggregation; why: string }>
  /** What it is in, where units.yaml says so. */
  unit: string | null
  /** What a balance adds up, in order, once it is solved, each with its colour. */
  terms: Colours | null
}
/** The colour of each label, as `paint` takes it. One that is `null` or not in it is grey. */
export type Colours = Record<string, string | null>
export interface Dimension {
  name: string
  kind: Kind
  /** Whether a solve went along it, slice by slice. */
  is_axis: boolean
  description: string
  labels: Cell[]
  colors: Colours
  /** The parameter that the model counts each label by, as a typical day by the days it stands for. */
  counted_by: string | null
  /** Whether a file under `places/` says where each label is, so that a map can be drawn. */
  has_places: boolean
}

/** How the numbers of many labels become one: added up, averaged, or the highest or lowest of them. */
export type Aggregation = 'sum' | 'mean' | 'max' | 'min'
export type Mark = 'table' | 'bar' | 'grouped' | 'line' | 'area' | 'cells' | 'map' | 'sankey'
/** Where a tile is on its dashboard of 12 columns. What it leaves open is up to `grid.ts`. */
export interface Place {
  left: number | null
  width: number | null
  height: number | null
}
/** A tile as a dashboard file has it: of a view by its columns, of an entry, whose value is the number drawn, a summary or a text. */
export interface Tile {
  title: string
  text: string | null
  summary: 'figures' | 'differences' | null
  view: string | null
  show: string | null
  mark: Mark
  x: string | null
  y: string | null
  color: string | null
  /** The column whose labels a dash or a texture tells apart. */
  pattern: string | null
  facet: string | null
  /** The column that has the other end of what runs from each label across. */
  to: string | null
  at: Record<string, Cell | Cell[]>
  range: Record<string, [Cell, Cell]>
  every: Record<string, string | number>
  over: Record<string, Aggregation>
  /** The dimensions whose numbers a duration curve sorts, over how long each lasts. */
  duration: string[] | null
  /** How long each of them lasts: a parameter that has it, or an expression. */
  lasts: string | null
  /** The case that the others are compared with: what is drawn is the change from it. */
  against: string | null
  /** Other entries as lines over the chart. A file has them, and the page keeps them. */
  lines: { show: string; title: string; at: Record<string, Cell | Cell[]>; over: Record<string, Aggregation> }[]
  /** Where the axis of the number starts and ends, or the colours of cells, with `null` for an end that the rows decide. */
  axis: [number | null, number | null] | null
  /** `size` puts the names of bars and cells from the largest to the smallest. */
  order: 'size' | null
  unit: string
  description: string
  place: Place
}
export type Labels = Record<string, Cell[]>
/** A line over a chart: its numbers, how they are aggregated where that is not as in the chart, and the notes on them. */
export type DrawnLine = { name: string } & ({ problem: string } | (Table & { aggregation: string; notes: string[] }))
/** What the server says of the rows of a tile: of an entry all but the last, and of a map the last two. */
export interface DrawnRows {
  /** How the numbers are aggregated, in a sentence, and the notes on them. */
  aggregation?: string
  notes?: string[]
  /** The expression that counts each label as often as the model does, where these numbers do not. */
  instead?: string | null
  /** What the numbers are in, as the spec has it, and what the length of a duration curve is in. */
  derived_unit?: string
  duration_unit?: string
  /** Whether they are prices or shares, two of which cannot be added up. */
  is_rate?: boolean
  /** The longitude and the latitude of each label, by the column that has it, and the file that says so. */
  places?: Record<string, { file: string; at: Record<string, [number, number]> }>
  /** The colour of each label that tells its parts apart, and of each name that a Sankey starts from. One that is not in it is grey. */
  colors: [Cell, string][]
  /** The column of `colors.yaml` in which a label gets another colour, for each that can have one. */
  colored_by?: Record<string, string>
  drawn_lines?: DrawnLine[]
}
export type DrawnTile = Tile & ({ problem: string } | (Table & DrawnRows))
export interface Filter {
  column: string
  pick: 'one' | 'many'
  options: Cell[]
  chosen: Cell[]
}
export interface Dashboard {
  title: string
  description: string
  filters: Filter[]
  labels: Labels
  tiles: DrawnTile[]
  /** What the file was when it was read, to say so when it is saved, or `null` where the project has none yet. */
  digest: string | null
}
export interface SavedDashboard {
  digest: string | null
  title: string
  description: string
  filters?: Record<string, 'one' | 'many'>
  tiles: { was: number | null; tile: Tile }[]
}

/** How far an entry, which is the title of the tile, is from what it is in the reference, all of it or at one label. */
export interface EntryDifference {
  tile: Tile
  at: Row
  before: number | null
  after: number | null
  /** How it is aggregated, in a sentence and in a few words. */
  aggregation: string
  words: string
  unit: string
  share: number
}

/** How one input of a case differs from that of the reference. */
export interface InputDifference {
  name: string
  rows: number
  of: number
  /** The label by its dimension, where all of those rows are at one. */
  at: Row
  before: number | null
  after: number | null
  /** What each number is multiplied by, where that is the same for all of them. */
  times: number | null
}

/** What makes a case differ from the reference. */
export interface CaseDifferences {
  inputs: InputDifference[]
  quantities: EntryDifference[]
  prices: EntryDifference[]
}

export interface Comparison {
  /** The run of each of the two. */
  runs: [string, string]
  /** Whether each of them has a solution. */
  answered: [boolean, boolean]
  spec: string[]
  sources: Record<string, (Table & { height: number }) | null>
  records: Table
  figures: Table | null
  quantities: EntryDifference[]
  prices: EntryDifference[]
}
export interface Model {
  markdown: string
  yaml: string
}

export interface Changes {
  commit: string
  branch: boolean
  files: { path: string; state: 'added' | 'changed' | 'removed'; diff: string[]; more: number }[]
  cases: { case: string; state: 'added' | 'changed' | 'removed'; before: CaseAnswer | null; now: CaseAnswer | null }[]
  /** The dashboards that have changed or draw a view that has, by the names of their files. */
  dashboards: string[]
}
/** A tile that has changed, before and now, with the keys and the files that changed it. */
export interface ChangedTile {
  keys: string[]
  before: DrawnTile | null
  now: DrawnTile | null
}
export interface ChangedDashboard {
  title: string
  keys: string[]
  tiles: ChangedTile[]
  same: number
  moved: number
  labels: Labels
  other_results: boolean
  unread: string | null
}
/** The run that answers a case, or `null` where nobody has solved it, or why there can be none. */
export type CaseAnswer = { run: string | null } | { problems: string[] }

/** What an agent has to do in a draft, and what it has said so far. */
export interface Task {
  text: string
  state: 'running' | 'done' | 'failed' | 'stopped'
  output: string
  started: string
  ended: string | null
}
/** A change beside the project, on a branch of its own. */
export interface Draft {
  name: string
  /** Its folder on the machine of the server. */
  path: string
  branch: string
  about: string
  /** The branch it is a change of. */
  base: string
  commits: { commit: string; by: string; at: string; message: string }[]
  /** What has changed since the last commit. */
  files: string[]
  /** How many commits are on no remote. */
  unsent: number
  pull: string | null
  link: string | null
  busy: boolean
  tasks: Task[]
}
export interface Drafts {
  /** Whether the server has an agent to ask. */
  agent: boolean
  /** Whether git is installed there, without which there are no drafts. */
  git: boolean
  /** Whether it opens other projects of its machine. */
  others: boolean
  /** The branch the project is on, and what has changed there since its last commit. */
  base: string | null
  files: string[]
  drafts: Draft[]
}

/** A project that was opened on the machine of the server. */
export interface KnownProject {
  name: string
  path: string
  /** The way to its page from where the server starts. */
  at: string
  key: string
}
export interface Projects {
  projects: KnownProject[]
  /** What a new one can start as, and what each is a model of. */
  examples: Record<string, string>
  /** Where a new one goes, unless somebody says otherwise. */
  folder: string
}

/** The problems a project folder or a query has, one per line, as the command line would print them. */
class Refused extends Error {}

/** Nothing came back, or the server does not know this page. A change that was sent may not have been made, and a question is asked again. */
class Silent extends Error {
  override message = silent === 'locked' ? 'The server has another key now. Try again with its new address.' : 'The server does not answer. Try again once it is back.'
}

/** How long to wait before the server is asked again, in milliseconds. */
const AGAIN = 2_000
/** Why the server says nothing: it is away, or this page does not have its key, which is a new one each time it starts. */
type Silence = 'away' | 'locked' | null
let silent: Silence = null
const listeners = new Set<() => void>()
const hear = (now: Silence) => {
  if (now === silent) return
  const before = silent
  silent = now
  for (const listener of listeners) listener()
  if (!before) window.setTimeout(knock, AGAIN)
  else if (!now) void refresh()
}
const knock = () => void (LIST ? call('projects', undefined, TOP) : call('jobs')).catch(() => silent && window.setTimeout(knock, AGAIN))
/** Whether and why the server has stopped answering. It is asked until it does, and then everything is read again. */
export const useSilent = () => useSyncExternalStore((listener) => (listeners.add(listener), () => listeners.delete(listener)), () => silent)

/** What a server in front of this one answers while this one is away. */
const AWAY = [502, 503, 504]

async function call<T>(path: string, init?: RequestInit, of = './'): Promise<T> {
  const headers = new Headers(init?.headers)
  headers.set('authorization', known())
  const response = await fetch(`${of}api/${path}`, { ...init, headers }).catch(() => null)
  hear(response === null || AWAY.includes(response.status) ? 'away' : response.status === 401 ? 'locked' : null)
  if (response === null || silent) throw new Silent()
  if (response.ok) return (response.status === 204 ? undefined : await response.json()) as T
  const text = await response.text()
  let problems: string[] | undefined
  try {
    problems = (JSON.parse(text) as { problems?: string[] }).problems
  } catch {
    problems = undefined
  }
  throw problems ? new Refused(problems.join('\n')) : new Error(`The server answered ${response.status}: ${text}`)
}

const post = (body: unknown, method = 'POST'): RequestInit => ({
  method,
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify(body),
})

export const client = new QueryClient({
  defaultOptions: {
    queries: { networkMode: 'always', retry: (n, error) => error instanceof Silent || (!(error instanceof Refused) && n < 2), retryDelay: (_, error) => (error instanceof Silent ? AGAIN : 300) },
    mutations: { networkMode: 'always' },
  },
})

/** What *path* answers, which is its name where nothing else is said. The name is the first of the *key*, by which it is read again. */
const useGet = <T>(key: QueryKey, path = key[0] as string, options: Partial<UseQueryOptions<T>> = {}) => useQuery<T>({ queryKey: key, queryFn: () => call<T>(path), ...options })

/** Everything that a file or a finished solve may have changed is read again. */
export const refresh = () => client.invalidateQueries({ predicate: ({ queryKey }) => queryKey[0] !== 'jobs' })
const reread = (...names: string[]) => Promise.all(names.map((name) => client.invalidateQueries({ queryKey: [name] })))
/** The same as `refresh`, done once what is *first* on screen is there. The rest asks every case again, which takes longer. */
const refreshAfter = (...first: string[]) => {
  void client.invalidateQueries({ predicate: ({ queryKey }) => !['jobs', ...first].includes(queryKey[0] as string) })
  return reread(...first)
}
/** A change, and what is read *then*, unless nothing came back: everything is read again once the server answers. */
const useSend = <T, R>(send: (what: T) => Promise<R>, then: () => Promise<unknown>) =>
  useMutation({ mutationFn: send, onSettled: (_, error: Error | null) => (error instanceof Silent ? undefined : then()) })

export const useProject = () => useGet<Project>(['project'])
export const useCheck = () => useGet<string[]>(['check'])
export const useStatus = () => useGet<Status[]>(['status'])
/** Every case, before anybody has asked whether its run is still the answer, which takes longer. */
export const useCases = () => useGet<ListedCase[]>(['cases'])
/** How the project is solved, and what else it could be. */
export const useSolving = () => useGet<Solving>(['solving'])
export const useEntries = () => useGet<{ entries: Entry[]; dimensions: Dimension[] }>(['entries'])
/** An expression over the entries, as an entry itself. */
export const useExpression = (text: string | null) => useGet<Entry>(['expression', text], `expression?${new URLSearchParams({ text: text ?? '' })}`, { enabled: text !== null })
export const useFigures = () => useGet<(Table & { note: string }) | null>(['figures'])
/** The model that a case was solved by, or that of the project, for none. */
export const useModel = (of: string) => useGet<Model>(['model', of], of ? `model/${encodeURIComponent(of)}` : 'model')

export const waiting = (job: Job) => job.state === 'queued' || job.state === 'running'
/** The solves asked for on this server, the last one first, followed while any of them is under way. */
export const useJobs = () => useGet<Job[]>(['jobs'], 'jobs', { refetchInterval: (query) => (query.state.data?.some(waiting) ? 500 : false) })

/**
 * One tile over the runs, with *cases* naming those it draws where that is not every one there is.
 *
 * Until it is there it is the tile before, where that is of the same entry: a chart never stands under another's name.
 */
export const useTile = (tile: Tile | null, cases: Record<string, string> | null = null) =>
  useQuery({
    queryKey: ['tile', tile, cases],
    queryFn: () => call<DrawnTile & { labels: Labels }>('tile', post({ tile, cases })),
    enabled: tile !== null,
    placeholderData: (before) => (before && before.show === tile?.show ? before : undefined),
  })

/** What a change is counted from: the last commit, or where the branch starts. */
export type Since = 'HEAD' | 'main'
export const useChanges = (since: Since) => useGet<Changes | null>(['changes', since], `changes?since=${since}`, { staleTime: 20_000 })
/** A dashboard that has changed, before and now, of some *cases*. */
export const useChangedDashboard = (since: Since, name: string, compared: string, cases: string[]) =>
  useGet<ChangedDashboard>(['changes', since, name, compared, cases], `changes/${since}/${encodeURIComponent(name)}?${new URLSearchParams(cases.map((one) => [compared, one]))}`)

/** What makes each of *cases* differ from the reference, which is the first of them. */
export const useDifferences = (cases: string[]) =>
  useGet<{ reference: string | null; others: Record<string, CaseDifferences> }>(['differences', cases], `differences?${new URLSearchParams(cases.map((one) => ['case', one]))}`, {
    enabled: cases.length > 0,
    placeholderData: (before) => before,
  })
export const useCompare = (one: string, other: string) =>
  useGet<Comparison>(['compare', one, other], `compare?${new URLSearchParams({ one, other })}`, { enabled: one !== '' && other !== '' })

/** The drafts of the project, wherever this page is. */
export const useDrafts = () => useQuery({ queryKey: ['drafts'], queryFn: () => call<Drafts>('drafts', undefined, HOME) })

/** All but the draft itself is read again, and what is still on its way is asked for anew: it may have been read before the change. */
const refreshDraft = async () => {
  const others = { predicate: ({ queryKey }: { queryKey: QueryKey }) => queryKey[0] !== 'draft' }
  await client.cancelQueries(others)
  await client.invalidateQueries(others)
}

/** The draft that this page is over, followed while an agent works in it. What it writes meanwhile is read again, and so is all that was read while the draft could not be heard of. */
export const useDraft = () =>
  useQuery({
    queryKey: ['draft'],
    queryFn: async () => {
      const before = client.getQueryData<Draft>(['draft'])
      const now = await call<Draft>(`drafts/${DRAFT}`, undefined, HOME)
      const work = ({ busy, files, commits }: Draft) => JSON.stringify([busy, files, commits.length])
      if (!before || work(before) !== work(now)) void refreshDraft()
      return now
    },
    enabled: DRAFT !== null,
    refetchInterval: (query) => (query.state.data?.busy ? 1_000 : false),
  })

const toDraft = <R>(what: string, body?: unknown, method = 'POST') => call<R>(`drafts/${DRAFT}${what}`, body === undefined ? { method } : post(body, method), HOME)
const rereadDrafts = () => reread('draft', 'drafts')
export const useStartDraft = () => useSend((draft: { name: string; about: string; along: boolean; task: string }) => call<Draft>('drafts', post(draft), HOME), rereadDrafts)
export const useDropDraft = () => useMutation({ mutationFn: () => toDraft<void>('?lost=true', undefined, 'DELETE') })
export const useCommit = () => useSend((text: string) => toDraft<Draft>('/commit', { text }), rereadDrafts)
export const usePropose = () => useSend((pull: { title: string; text: string }) => toDraft<{ pull: string | null; link: string | null; problem: string | null }>('/propose', pull), rereadDrafts)
export const useStartAgent = () => useSend((text: string) => toDraft<Draft>('/agent', { text }), rereadDrafts)
export const useStopAgent = () => useSend(() => toDraft<void>('/agent', undefined, 'DELETE'), rereadDrafts)

export const useProjects = () => useQuery({ queryKey: ['projects'], queryFn: () => call<Projects>('projects', undefined, TOP) })
/** Open the project at a path, or make one there as a copy of an example. */
export const useOpen = () => useSend((project: { path: string; example: string | null }) => call<KnownProject>('projects', post(project), TOP), () => reread('projects'))
export const useForget = () => useSend((key: string) => call<void>(`projects/${key}`, { method: 'DELETE' }, TOP), () => reread('projects'))

export const dashboardFile = (name: string) => `dashboards/${name}.yaml`
const getDashboard = (name: string, chosen: URLSearchParams) => call<Dashboard>(`dashboards/${encodeURIComponent(name)}?${chosen}`)
const putDashboard = (name: string, dashboard: SavedDashboard) => call<{ digest: string }>(`dashboards/${name}`, post(dashboard, 'PUT'))
export const useDashboard = (name: string, chosen: URLSearchParams) =>
  useQuery({
    queryKey: ['dashboard', name, chosen.toString()],
    queryFn: () => getDashboard(name, chosen),
    enabled: name !== '',
    placeholderData: (before, query) => (query?.queryKey[1] === name ? before : undefined),
  })
export const useSaveDashboard = () =>
  useSend(({ name, dashboard }: { name: string; dashboard: SavedDashboard }) => putDashboard(name, dashboard), () => refreshAfter('dashboard'))

/** The text of each tile of a dashboard, as its file has it or would once it is saved, and the line it starts on. */
export const useTileTexts = (name: string, dashboard: SavedDashboard) =>
  useQuery({
    queryKey: ['texts', name, dashboard],
    queryFn: () => call<{ tiles: { line: number; text: string }[]; there: boolean; saved: boolean }>(`dashboards/${encodeURIComponent(name)}/text`, post(dashboard)),
    staleTime: 0,
  })

/** A tile of a dashboard that is being changed. */
export interface EditedTile {
  /** What it is told apart by while it moves. */
  id: string
  /** Its place in the file, of which it keeps the comments, or `null` where it is new. */
  was: number | null
  /** The tile of the file whose rows it draws, or `null` where it needs none. */
  drawn: number | null
  tile: Tile
}
/** What can be changed on a dashboard in the page. */
export interface EditedDashboard {
  title: string
  description: string
  tiles: EditedTile[]
}
export type DashboardEdit = SteppedEdit<EditedDashboard>

const FIELDS = Object.keys(BLANK) as (keyof Tile)[]
/** A tile as a file has it, without the rows it came with. */
const bare = (tile: Tile) => Object.fromEntries(FIELDS.map((field) => [field, tile[field]])) as unknown as Tile
let last = 0
/** An id for a new tile, which no other has. */
export const newId = () => `new ${++last}`
export const editedTile = (tile: Tile, at: number): EditedTile => ({ id: `${at}`, was: at, drawn: at, tile: bare(tile) })

/** What a new file has to be told of *filters*. One that is there keeps its own. */
export const savedFilters = ({ digest, filters }: Dashboard): Pick<SavedDashboard, 'filters'> =>
  digest === null ? { filters: Object.fromEntries(filters.map(({ column, pick }) => [column, pick])) } : {}

/** Put a tile on a dashboard that is there, in place of the one *at* or after the last, as the file is now. An edit of the dashboard stays one. */
export const usePin = () =>
  useSend(
    async ({ name, at = null, tile: tileFor }: { name: string; at?: number | null; tile: (dashboard: Dashboard) => Tile }) => {
      const dashboard = await getDashboard(name, new URLSearchParams())
      const tiles = dashboard.tiles.map((tile, was) => ({ was, tile: bare(tile) }) as SavedDashboard['tiles'][number])
      const tile = tileFor(dashboard)
      if (at !== null && tiles[at]) tiles[at] = { was: at, tile }
      else tiles.push({ was: null, tile })
      const { digest } = await putDashboard(name, { digest: dashboard.digest, title: dashboard.title, description: dashboard.description, ...savedFilters(dashboard), tiles })
      const edit = edits.get(dashboardFile(name)) as DashboardEdit | undefined
      if (edit?.digest !== dashboard.digest) return
      const pinned = (one: EditedDashboard): EditedDashboard => ({
        ...one,
        tiles:
          tiles.length > dashboard.tiles.length
            ? [...one.tiles, editedTile(tile, tiles.length - 1)]
            : one.tiles.map((other) => (other.drawn === at ? { ...other, tile: { ...tile, title: other.tile.title, description: other.tile.description, place: other.tile.place } } : other)),
      })
      const next: DashboardEdit = { ...edit, digest, past: edit.past.map(pinned), now: pinned(edit.now), next: edit.next.map(pinned) }
      edits.set(dashboardFile(name), next)
    },
    () => refreshAfter('dashboard'),
  )

/** A file of the project as it is written. */
export interface Text extends Edit {
  text: string
}
const pathOf = (file: string) => `files/${file.split('/').map(encodeURIComponent).join('/')}`
/** The files that can be typed into: the model, how it is solved, and its tables. */
export const useFiles = () => useGet<string[]>(['files'])
export const useText = (file: string) => useGet<Text>(['text', file], pathOf(file))
export const useSaveText = (file: string) => useSend((text: Text) => call<{ digest: string }>(pathOf(file), post(text, 'PUT')), () => refreshAfter('text'))

export type QueryAnswer = Table & Pick<DrawnRows, 'places' | 'colors'> & { more: boolean; problem: string | null; labels: Labels }
export const useSql = () => useMutation({ mutationFn: (query: { sql: string; tile: Tile | null }) => call<QueryAnswer>('query', post(query)) })

export const useSaveSolving = () =>
  useSend((solving: Pick<Solving, 'digest' | 'arguments'>) => call<{ digest: string }>('solving', post(solving, 'PUT')), () => refreshAfter('solving'))

/** *drawn* in the colours that its labels have *now*, by column. */
function inColours<T extends DrawnTile>(drawn: T, now: Recolored['colors']): T {
  if (!('colors' in drawn) || !drawn.colored_by) return drawn
  const found = new Map(drawn.colors.map((one) => [String(one[0]), one]))
  for (const [label, column] of Object.entries(drawn.colored_by)) {
    if (!Object.hasOwn(now, column) || !Object.hasOwn(now[column]!, label)) continue
    const color = now[column]![label]!
    if (color === null) found.delete(label)
    else found.set(label, [found.get(label)?.[0] ?? label, color])
  }
  return { ...drawn, colors: [...found.values()] }
}
/** A change of `colors.yaml`, each saved after the one before. The charts have its colours once it is saved, and are read again after the last, which takes longer. */
const useColour = <T>(path: string) =>
  useMutation({
    mutationKey: ['colours'],
    scope: { id: 'colours' },
    mutationFn: (edited: T) => call<Recolored>(path, post(edited, 'PUT')),
    onSuccess: ({ colored, colors }) => {
      client.setQueryData<Project>(['project'], (project) => project && { ...project, colored })
      client.setQueriesData<DrawnTile>({ queryKey: ['tile'] }, (tile) => tile && inColours(tile, colors))
      client.setQueriesData<Dashboard>({ queryKey: ['dashboard'] }, (all) => all && { ...all, tiles: all.tiles.map((tile) => inColours(tile, colors)) })
    },
    onSettled: (_, error) => {
      if (!(error instanceof Silent) && client.isMutating({ mutationKey: ['colours'] }) === 1) void refreshAfter('project', 'dashboard', 'tile')
    },
  })
/** Give a label another colour, or `null` for an automatic one, in the file as it is now. */
export const useRecolor = () => useColour<{ column: string; label: string; color: string | null; chart: string; shown: Record<string, string> }>('colors')
/** Draw all labels of a column in another scale, or for `null` in an automatic one. */
export const useRescale = () => useColour<{ column: string; scale: string | null }>('scales')
/** Solve each of *selects* on its own, one after another. */
export const useSolve = () => useSend((selects: Select[]) => Promise.all(selects.map((select) => call<Job>('jobs', post({ select })))), () => reread('jobs'))
export const useCancel = () => useSend((job: number) => call<void>(`jobs/${job}`, { method: 'DELETE' }), () => reread('jobs'))
