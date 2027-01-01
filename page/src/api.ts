/** What the server answers, and the hooks that ask it. `serve.py` is the other half of every type here. */
import { QueryClient, useMutation, useQuery } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'

import { drafts, type Stepped, type Unsaved } from './drafts'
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
  /** What tells one case from another: the dimension that the overview compares, or `run`. */
  by: string
  /** Whether it has a model to solve, and is no folder of archives alone. */
  solves: boolean
  views: string[]
  dashboards: Record<string, string>
  /** The colour a label is given by name, by dimension. */
  colors: Record<string, Record<string, string>>
  /** The case that comes first and that others are held against, if the project names one. */
  reference: string | null
}

/** The labels to solve of each dimension that is not solved whole. */
export type Select = Record<string, string[]>
/** What is put beside another: a run, or what a run has at one label of what is compared. */
export interface Listed {
  case: string
  /** The run it is from, as every question to the server takes it, or `null` before it is solved. */
  run: string | null
  /** The one of what is compared that it is, or `null` where all of a run is the case. */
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
  /** Whether it is an archive that was not solved here. */
  given: boolean
}
export type Status = Listed & { state: 'current' | 'changed' | 'unsolved' | 'given' | 'refused'; problems?: string[] }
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
export interface Choice {
  name: string
  /** Its labels, in order. */
  labels: string[]
  ordered: boolean
  /** Whether no two of its labels are tied, so that some of them have the answers that they have among all. */
  apart: boolean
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
  dimensions: Choice[]
}
export interface Job {
  id: number
  select: Select
  label: string
  state: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  run: string | null
  error: string | null
  submitted: string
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
  /** Whether it is one for all cases that were solved together, because its model does not tell them apart there. */
  whole: boolean
  /** How it is put together over each dimension, and why, where its maths says so. */
  usual: Record<string, { how: How; why: string }>
  /** What it is in, where units.yaml says so. */
  unit: string | null
  /** What an equation adds up, in order, once it is solved. */
  terms: Terms | null
}
/** The terms of an equation by name: the dimension that each is a label of, and whether the data alone decide it, as they do a load. */
export type Terms = Record<string, { of: string | null; given: boolean }>
export interface Dimension {
  name: string
  kind: Kind
  swept: boolean
  description: string
  labels: Cell[]
  /** The parameter that the model counts each label by, as a typical day by the days it stands for. */
  counted: string | null
  /** Whether a file under `places/` says where each label is, so that a map can be drawn. */
  placed: boolean
}

/** How labels are put together: added up, averaged, or the highest or lowest of them. */
export type How = 'sum' | 'mean' | 'max' | 'min'
export type Mark = 'table' | 'bar' | 'grouped' | 'line' | 'area' | 'cells' | 'map' | 'sankey'
/** Where a tile is on its board of 12 columns. What it leaves open is up to `grid.ts`. */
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
  facet: string | null
  /** The column that has the other end of what runs from each label across. */
  to: string | null
  at: Record<string, Cell | Cell[]>
  range: Record<string, [Cell, Cell]>
  every: Record<string, string | number>
  over: Record<string, How>
  /** The dimensions whose numbers a duration curve sorts, over how long each lasts. */
  duration: string[] | null
  /** How long each of them lasts: a parameter that has it, or an expression. */
  lasts: string | null
  /** The case that the others are held against: what is drawn is the change from it. */
  against: string | null
  /** Other entries as lines over the chart, by name or with what they do otherwise. A file has them, and the page keeps them. */
  lines: (string | { show: string; title: string; at: Record<string, Cell | Cell[]>; over: Record<string, How> })[]
  /** Where the axis of the number starts and ends, or the colours of cells, with `null` for an end that the rows decide. */
  axis: [number | null, number | null] | null
  /** `size` puts the names of bars and cells from the largest to the smallest. */
  order: 'size' | null
  unit: string
  description: string
  place: Place
}
export type Labels = Record<string, Cell[]>
/** A line over a chart: its numbers, what was done to them where that is not what the chart says of its own, and what to mind in them. */
export type Crossed = { name: string } & ({ problem: string } | (Table & { said: string; mind: string[] }))
/** What the server says of the rows of a tile: of an entry all but the last, and of a map the last two. */
export interface Drawing {
  /** What was done to the numbers, and what there is to mind in them. */
  said?: string
  mind?: string[]
  /** The expression that counts each label as often as the model does, where these numbers do not. */
  instead?: string
  /** What the numbers are in, and what the length of a duration curve is in. */
  measured?: string
  lasting?: string
  /** Whether they are prices or shares, two of which come to nothing together. */
  rate?: boolean
  /** The longitude and the latitude of each label, by the column that has it, and the file that says so. */
  places?: Record<string, { file: string; at: Record<string, [number, number]> }>
  terms?: Terms
  crossed?: Crossed[]
}
export type Shown = Tile & ({ problem: string } | (Table & Drawing))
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
  tiles: Shown[]
  /** What the file was when it was read, to say so when it is saved, or `null` where the project has none yet. */
  digest: string | null
}
export interface Board {
  digest: string | null
  title: string
  description: string
  filters?: Record<string, 'one' | 'many'>
  tiles: { was: number | null; tile: Tile }[]
}

/** How far an entry, which is the title of the tile, is from what it is in another case, as `effects.py` has it: whole, or at the label its change is in. */
export interface Move {
  tile: Tile
  at: Row
  before: number | null
  after: number | null
  how: string
  said: string
  unit: string
  share: number
}

/** How one input of a case is another than in the first, as `effects.py` has it. */
export interface Given {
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

export interface Comparison {
  /** What tells each of them from every other, as `run` of a case. */
  runs: [string, string]
  /** Whether each of them has a solution. */
  answered: [boolean, boolean]
  spec: string[]
  sources: Record<string, (Table & { height: number }) | null>
  records: Table
  figures: Table | null
  quantities: Move[]
  prices: Move[]
}
export interface Model {
  markdown: string
  yaml: string
}

export interface Changes {
  commit: string
  branch: boolean
  files: { path: string; state: 'added' | 'changed' | 'removed'; diff: string[]; left: number }[]
  cases: { case: string; state: 'added' | 'changed' | 'removed'; before: Asking | null; now: Asking | null }[]
  /** The boards that are written otherwise or draw a view that is, by the names of their files. */
  boards: string[]
}
/** A tile that is written otherwise, as it was and as it is, with the keys and the files that make it so. */
export interface Redrawn {
  by: string[]
  was: Shown | null
  now: Shown | null
}
/** A board beside what it was, as `redrawn.py` has it. */
export interface ChangedBoard {
  title: string
  by: string[]
  tiles: Redrawn[]
  same: number
  moved: number
  labels: Labels
  apart: boolean
  unread: string | null
}
/** The run that answers a case, or `null` where nobody has solved it, or why there can be none. */
export type Asking = { run: string | null } | { problems: string[] }

/** What an agent was asked in a draft, and what it has said so far. */
export interface Task {
  asked: string
  state: 'running' | 'done' | 'failed' | 'stopped'
  said: string
  started: string
  ended: string | null
}
/** A change beside the project, on a branch of its own. */
export interface Beside {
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
export interface Besides {
  /** Whether the server has an agent to ask. */
  agent: boolean
  /** Whether git is installed there, without which there are no drafts. */
  git: boolean
  /** Whether it opens other projects of its machine. */
  others: boolean
  /** The branch the project is on, and what has changed there since its last commit. */
  base: string | null
  files: string[]
  drafts: Beside[]
}

/** A project that was opened on the machine of the server. */
export interface Known {
  name: string
  path: string
  /** The way to its page from where the server starts. */
  at: string
  key: string
}
export interface Projects {
  projects: Known[]
  /** What a new one can start as, and what each is a model of. */
  examples: Record<string, string>
  /** Where a new one goes, unless somebody says otherwise. */
  folder: string
}

/** The problems a project folder or a query has, one per line, as the command line would print them. */
export class Refused extends Error {}

/** Nothing came back, or the server does not know this page. A change that was sent may not have been made, and a question is asked again. */
export class Silent extends Error {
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

export const useProject = () => useQuery({ queryKey: ['project'], queryFn: () => call<Project>('project') })
export const useCheck = () => useQuery({ queryKey: ['check'], queryFn: () => call<string[]>('check') })
export const useStatus = () => useQuery({ queryKey: ['status'], queryFn: () => call<Status[]>('status') })
/** Every case, before anybody has asked whether its run is still the answer, which takes longer. */
export const useCases = () => useQuery({ queryKey: ['cases'], queryFn: () => call<Listed[]>('cases') })
/** How the project is solved, and what else it could be. */
export const useSolving = () => useQuery({ queryKey: ['solving'], queryFn: () => call<Solving>('solving') })

export const waiting = (job: Job) => job.state === 'queued' || job.state === 'running'

/** The solves asked for on this server, the last one first, followed while any of them is under way. */
export const useJobs = () =>
  useQuery({
    queryKey: ['jobs'],
    queryFn: () => call<Job[]>('jobs'),
    refetchInterval: (query) => (query.state.data?.some(waiting) ? 500 : false),
  })

export const useEntries = () =>
  useQuery({ queryKey: ['entries'], queryFn: () => call<{ entries: Entry[]; dimensions: Dimension[] }>('entries') })
/** An expression over the entries, as an entry itself. */
export const useExpression = (text: string | null) =>
  useQuery({ queryKey: ['expression', text], queryFn: () => call<Entry>(`expression?${new URLSearchParams({ text: text! })}`), enabled: text !== null })
export const useFigures = () => useQuery({ queryKey: ['figures'], queryFn: () => call<(Table & { note: string }) | null>('figures') })

/**
 * One tile over the runs, with *cases* naming those it draws where that is not every one there is.
 *
 * Until it is there it is the tile before, where that is of the same entry: a chart never stands under another's name.
 */
export const useTile = (tile: Tile | null, cases: Record<string, string> | null = null) =>
  useQuery({
    queryKey: ['tile', tile, cases],
    queryFn: () => call<Shown & { labels: Labels }>('tile', post({ tile, cases })),
    enabled: tile !== null,
    placeholderData: (before) => (before && before.show === tile?.show ? before : undefined),
  })

export const useChanges = (since: 'HEAD' | 'main') =>
  useQuery({ queryKey: ['changes', since], queryFn: () => call<Changes | null>(`changes?since=${since}`), staleTime: 20_000 })

/** A board that has changed, there or removed, as it was beside what it is, of some *cases*. */
export const useChangedBoard = (since: 'HEAD' | 'main', name: string, by: string, cases: string[]) =>
  useQuery({
    queryKey: ['changes', since, name, by, cases],
    queryFn: () => call<ChangedBoard>(`changes/${since}/${encodeURIComponent(name)}?${new URLSearchParams(cases.map((one) => [by, one]))}`),
  })

/** The drafts of the project, wherever this page is. */
export const useDrafts = () => useQuery({ queryKey: ['drafts'], queryFn: () => call<Besides>('drafts', undefined, HOME) })

/** All but the draft itself is read again, and what is still on its way is asked for anew: it may have been read before the change. */
const anew = async () => {
  const others = { predicate: ({ queryKey }: { queryKey: readonly unknown[] }) => queryKey[0] !== 'draft' }
  await client.cancelQueries(others)
  await client.invalidateQueries(others)
}

/** The draft that this page is over, followed while an agent works in it. What it writes meanwhile is read again, and so is all that was read while the draft could not be heard of. */
export const useDraftHere = () =>
  useQuery({
    queryKey: ['draft'],
    queryFn: async () => {
      const before = client.getQueryData<Beside>(['draft'])
      const now = await call<Beside>(`drafts/${DRAFT}`, undefined, HOME)
      const work = ({ busy, files, commits }: Beside) => JSON.stringify([busy, files, commits.length])
      if (!before || work(before) !== work(now)) void anew()
      return now
    },
    enabled: DRAFT !== null,
    refetchInterval: (query) => (query.state.data?.busy ? 1_000 : false),
  })

export const useProjects = () => useQuery({ queryKey: ['projects'], queryFn: () => call<Projects>('projects', undefined, TOP) })
const listed = <T, R>(send: (asked: T) => Promise<R>) => useMutation({ mutationFn: send, onSettled: after(() => client.invalidateQueries({ queryKey: ['projects'] })) })
/** Open the project at a path, or make one there as a copy of an example. */
export const useOpen = () => listed((asked: { path: string; example: string | null }) => call<Known>('projects', post(asked), TOP))
export const useForget = () => listed((key: string) => call<void>(`projects/${key}`, { method: 'DELETE' }, TOP))

const told = <T, R = void>(send: (asked: T) => Promise<R>) =>
  useMutation({ mutationFn: send, onSettled: after(() => Promise.all([client.invalidateQueries({ queryKey: ['draft'] }), client.invalidateQueries({ queryKey: ['drafts'] })])) })
const inDraft = <R>(what: string, body?: unknown, method = 'POST') => call<R>(`drafts/${DRAFT}${what}`, body === undefined ? { method } : post(body, method), HOME)
export const useStartDraft = () => told((asked: { name: string; about: string; along: boolean; task: string }) => call<Beside>('drafts', post(asked), HOME))
export const useDropDraft = () => useMutation({ mutationFn: () => inDraft<void>('?lost=true', undefined, 'DELETE') })
export const useCommit = () => told((text: string) => inDraft<Beside>('/commit', { text }))
export const usePropose = () => told((asked: { title: string; text: string }) => inDraft<{ pull: string | null; link: string | null; problem: string | null }>('/propose', asked))
export const useAsk = () => told((text: string) => inDraft<Beside>('/agent', { text }))
export const useStop = () => told(() => inDraft<void>('/agent', undefined, 'DELETE'))

const dashboard = (name: string, chosen: URLSearchParams) => call<Dashboard>(`dashboards/${encodeURIComponent(name)}?${chosen}`)
const FIELDS = Object.keys(BLANK) as (keyof Tile)[]
/** A tile as a file has it, without the rows it came with. */
export const bare = (tile: Tile) => Object.fromEntries(FIELDS.map((field) => [field, tile[field]])) as unknown as Tile

/** What follows a change, unless nothing came back: then everything is read again once the server answers. */
const after = (then: () => Promise<unknown>) => (_: unknown, error: Error | null) => (error instanceof Silent ? undefined : then())

/** Everything that a file or a finished solve may have changed is read again. */
export const refresh = () => client.invalidateQueries({ predicate: ({ queryKey }) => queryKey[0] !== 'jobs' })
/** The same, done once what is *first* on screen is there. The rest asks every case again, which takes longer. */
const reread = (first: string) => {
  void client.invalidateQueries({ predicate: ({ queryKey }) => queryKey[0] !== 'jobs' && queryKey[0] !== first })
  return client.invalidateQueries({ queryKey: [first] })
}

/** What a new file has to be told of *filters*. One that is there keeps its own. */
export const filed = ({ digest, filters }: Dashboard): Pick<Board, 'filters'> =>
  digest === null ? { filters: Object.fromEntries(filters.map(({ column, pick }) => [column, pick])) } : {}

export const useSaveBoard = () =>
  useMutation({ mutationFn: ({ name, board }: { name: string; board: Board }) => save(name, board), onSettled: after(() => reread('dashboard')) })
export const boardFile = (name: string) => `dashboards/${name}.yaml`
const save = (name: string, board: Board) => call<{ digest: string }>(`dashboards/${name}`, post(board, 'PUT'))

/** The text of each tile of a board, as its file has it or would once it is saved, and the line it starts on. */
export const useWritten = (name: string, board: Board) =>
  useQuery({
    queryKey: ['written', name, board],
    queryFn: () => call<{ tiles: { line: number; text: string }[]; there: boolean; saved: boolean }>(`dashboards/${encodeURIComponent(name)}/text`, post(board)),
    staleTime: 0,
  })

/** A tile of a board that is being changed. */
export interface Placed {
  /** What it is told apart by while it moves. */
  id: string
  /** Its place in the file, of which it keeps the comments, or `null` where it is new. */
  was: number | null
  /** The tile of the file whose rows it draws, or `null` where it needs none. */
  of: number | null
  tile: Tile
}
/** What can be changed on a board in the page. */
export interface Sketch {
  title: string
  description: string
  tiles: Placed[]
}
/** What was changed on a board and is not in its file yet. */
export type Draft = Stepped<Sketch>

let last = 0
/** A name for a new tile, which no other has. */
export const another = () => `new ${++last}`
export const placed = (tile: Tile, at: number): Placed => ({ id: `${at}`, was: at, of: at, tile: bare(tile) })

/** Put a tile on a board that is there, in place of the one *at* or after the last, as the file is now. A draft of the board stays one. */
export const usePin = () =>
  useMutation({
    mutationFn: async ({ name, at, of }: { name: string; at: number | null; of: (board: Dashboard) => Tile }) => {
      const board = await dashboard(name, new URLSearchParams())
      const tiles = board.tiles.map((tile, was) => ({ was, tile: bare(tile) }) as Board['tiles'][number])
      const tile = of(board)
      if (at !== null && tiles[at]) tiles[at] = { was: at, tile }
      else tiles.push({ was: null, tile })
      const { digest } = await save(name, { digest: board.digest, title: board.title, description: board.description, ...filed(board), tiles })
      const draft = drafts.get(boardFile(name)) as Draft | undefined
      if (draft?.digest !== board.digest) return
      const pinned = (sketch: Sketch): Sketch => ({
        ...sketch,
        tiles:
          tiles.length > board.tiles.length
            ? [...sketch.tiles, placed(tile, tiles.length - 1)]
            : sketch.tiles.map((one) => (one.of === at ? { ...one, tile: { ...tile, title: one.tile.title, description: one.tile.description, place: one.tile.place } } : one)),
      })
      const next: Draft = { ...draft, digest, past: draft.past.map(pinned), now: pinned(draft.now), next: draft.next.map(pinned) }
      drafts.set(boardFile(name), next)
    },
    onSettled: after(() => reread('dashboard')),
  })

export const useDashboard = (name: string, chosen: URLSearchParams) =>
  useQuery({
    queryKey: ['dashboard', name, chosen.toString()],
    queryFn: () => dashboard(name, chosen),
    enabled: name !== '',
    placeholderData: (before, query) => (query?.queryKey[1] === name ? before : undefined),
  })

/** What a case was given otherwise than the first, and what came of it. */
export interface Differing {
  inputs: Given[]
  quantities: Move[]
  prices: Move[]
}
/** What makes each of *cases* differ from the first of them. */
export const useDifferences = (cases: string[]) =>
  useQuery({
    queryKey: ['differences', cases],
    queryFn: () => call<{ first: string | null; others: Record<string, Differing> }>(`differences?${new URLSearchParams(cases.map((one) => ['case', one]))}`),
    enabled: cases.length > 0,
    placeholderData: (before) => before,
  })

export const useCompare = (one: string, other: string) =>
  useQuery({
    queryKey: ['compare', one, other],
    queryFn: () => call<Comparison>(`compare?${new URLSearchParams({ one, other })}`),
    enabled: one !== '' && other !== '',
  })

/** The model that a case was solved by, or that of the project, for none. */
export const useModel = (of: string) => useQuery({ queryKey: ['model', of], queryFn: () => call<Model>(of ? `model/${encodeURIComponent(of)}` : 'model') })

/** A file of the project as it is written. */
export interface Text extends Unsaved {
  text: string
}
const typedAt = (file: string) => `files/${file.split('/').map(encodeURIComponent).join('/')}`
/** The files that can be typed into: the model, how it is solved, and its tables. */
export const useFiles = () => useQuery({ queryKey: ['files'], queryFn: () => call<string[]>('files') })
export const useText = (file: string) => useQuery({ queryKey: ['text', file], queryFn: () => call<Text>(typedAt(file)) })
export const useSaveText = (file: string) =>
  useMutation({ mutationFn: (typed: Text) => call<{ digest: string }>(typedAt(file), post(typed, 'PUT')), onSettled: after(() => reread('text')) })

export type Answer = Table & Pick<Drawing, 'places'> & { more: boolean; problem: string | null; labels: Labels }
export const useSelect = () =>
  useMutation({ mutationFn: (asked: { sql: string; tile: Tile | null }) => call<Answer>('query', post(asked)) })

export const useSaveSolving = () =>
  useMutation({ mutationFn: (asked: Pick<Solving, 'digest' | 'arguments'>) => call<{ digest: string }>('solving', post(asked, 'PUT')), onSettled: after(() => reread('solving')) })

/** Solve each of what is *asked* on its own, one after another. */
export const useSolve = () =>
  useMutation({
    mutationFn: (asked: Select[]) => Promise.all(asked.map((select) => call<Job>('jobs', post({ select })))),
    onSettled: after(() => client.invalidateQueries({ queryKey: ['jobs'] })),
  })

export const useCancel = () =>
  useMutation({
    mutationFn: (job: number) => call<void>(`jobs/${job}`, { method: 'DELETE' }),
    onSettled: after(() => client.invalidateQueries({ queryKey: ['jobs'] })),
  })
