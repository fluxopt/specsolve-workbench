/** What the server answers, and the hooks that ask it. `serve.py` is the other half of every type here. */
import { QueryClient, useMutation, useQuery, type Query } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'

import { drafts, type Stepped, type Unsaved } from './drafts'
import { DRAFT, enter, HOME } from './place'
import { BLANK } from './view'

export type Cell = string | number | boolean | null
export type Row = Record<string, Cell>
export type Kind = 'number' | 'time' | 'text'
export interface Table {
  columns: Record<string, Kind>
  rows: Row[]
}

export type Value = string | number | boolean
export interface Lever {
  default: Value
  choices: Value[]
  description: string
}
export interface Project {
  name: string
  /** Who looks, on the server of a team, and whether only a draft changes what the page is over. */
  person: string | null
  fixed: boolean
  levers: Record<string, Lever>
  scenarios: Record<string, { description: string; levers: Record<string, Value>; patches: string[] }>
  views: string[]
  dashboards: Record<string, string>
  /** The colour a label is given by name, by dimension. */
  colors: Record<string, Record<string, string>>
}

export interface Status {
  scenario: string
  run: string | null
  status: string | null
  state: 'current' | 'changed' | 'unsolved' | 'refused'
  problems?: string[]
}
export interface Run {
  run: string
  status: string
  conflict: string | null
  asked: Record<string, { levers: Record<string, Value>; at: string; commit: string | null }>
}
export interface Job {
  id: number
  scenario: string
  levers: Record<string, Value>
  label: string
  /** Who asked for it, on the server of a team, and how many solves come before it. */
  by: string | null
  ahead: number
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
  scenarios: string[]
  /** How it is put together over each dimension, and why, where its maths says so. */
  usual: Record<string, { how: How; why: string }>
  /** What it is in, where project.yaml says so. */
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
  /** The parameter that says how many each label stands for. */
  stands: string | null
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
  /** The scenario that the others are held against: what is drawn is the change from it. */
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

/** How far an entry is from what it is in another case, as `effects.py` has it: whole, or at the label its change is in. */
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

export interface Comparison {
  runs: [string, string]
  levers: Record<string, [Value, Value]>
  spec: string[]
  sources: Record<string, (Table & { height: number }) | null>
  objective: Table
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
  scenarios: { scenario: string; state: 'added' | 'changed' | 'removed'; before: Asking | null; now: Asking | null }[]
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
/** The run that would answer a scenario, and whether it is there, or why there can be none. */
export type Asking = { run: string; solved: boolean } | { problems: string[] }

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
  /** Who started it, where that is known. */
  by: string | null
  /** The branch it is a change of, how many commits that has got since, and whether it has all that the draft changes. */
  base: string
  behind: number
  landed: boolean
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
  /** Why the project of a team is not what its repository has. */
  problem: string | null
  /** The branch the project is on, its last commit, and what has changed there since. */
  base: string | null
  commit: string | null
  files: string[]
  drafts: Pick<Beside, 'name' | 'about' | 'by' | 'busy'>[]
}

/** The problems a project folder or a query has, one per line, as the command line would print them. */
export class Refused extends Error {}

/** Nothing came back. A change that was sent may not have been made, and a question is asked again. */
export class Silent extends Error {
  override message = silent === 'out' ? 'You are no longer signed in. Try again once you are.' : 'The server does not answer. Try again once it is back.'
}

/** How long to wait before the server is asked again, in milliseconds. */
const AGAIN = 2_000
/** Why nothing comes back: the server is `away`, or whoever looks is signed `out`. */
let silent: 'away' | 'out' | null = null
const listeners = new Set<() => void>()
const hear = (now: typeof silent) => {
  if (now === silent) return
  const before = silent
  silent = now
  for (const listener of listeners) listener()
  if (now === null) void refresh()
  else if (before === null) window.setTimeout(knock, AGAIN)
}
const knock = () => void call('jobs').catch(() => silent && window.setTimeout(knock, AGAIN))
/** Why the server has stopped answering, if it has. It is asked until it does again, and then everything is read again. */
export const useSilent = () => useSyncExternalStore((listener) => (listeners.add(listener), () => listeners.delete(listener)), () => silent)

/** What a server in front of this one answers while this one is away. */
const AWAY = [502, 503, 504]

async function call<T>(path: string, init?: RequestInit, of = './'): Promise<T> {
  const response = await fetch(`${of}api/${path}`, init).catch(() => null)
  hear(response === null || AWAY.includes(response.status) ? 'away' : response.status === 401 ? 'out' : null)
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

/** What is asked for the first time just now and is asked once more after that, however often something changes meanwhile. */
const again = new Map<Query, Promise<void>>()
async function repeat(query: Query): Promise<void> {
  await query.fetch().catch(() => undefined)
  again.delete(query)
  await client.invalidateQueries({ predicate: (one) => one === query })
}
/**
 * Ask again for what *match* takes, by the first part of its key. TanStack Query does that for all that has an answer already.
 * What is still asked for the first time it leaves at that, though the answer may be from before the change. So that one is
 * shown, and asked for once more.
 */
async function anew(match: (key: unknown) => boolean): Promise<void> {
  const some = { predicate: ({ queryKey }: Query) => match(queryKey[0]) }
  const first = client.getQueryCache().findAll(some).filter(({ state }) => state.data === undefined && state.fetchStatus !== 'idle')
  for (const query of first) if (!again.has(query)) again.set(query, repeat(query))
  await Promise.all([client.invalidateQueries(some), ...first.map((query) => again.get(query))])
}

/** A change that waits for a draft to go into: what goes on once there is one, and what gives it up. */
interface Homeless {
  go: () => void
  drop: (why: Error) => void
}
let homeless: Homeless | null = null
const around = new Set<() => void>()
const wait = (next: Homeless | null) => {
  homeless = next
  for (const tell of around) tell()
}
export const useHomeless = () => useSyncExternalStore((listener) => (around.add(listener), () => around.delete(listener)), () => homeless)

/** Write a file. Where only a draft changes the project, one is started first, and the page goes on in it. */
async function write<T>(path: string, body: unknown): Promise<T> {
  if (client.getQueryData<Project>(['project'])?.fixed) await new Promise<void>((go, drop) => wait({ go, drop })).finally(() => wait(null))
  return call<T>(path, post(body, 'PUT'))
}
/** Go on in the draft that was just *made* with what waits for one. The page knows it at once, because without it there is no page. */
export function moveIn(made: Beside, waits: Homeless): void {
  enter(made.name)
  client.setQueryData<Beside>(['draft'], made)
  client.setQueryData<Project>(['project'], (project) => project && { ...project, fixed: false })
  void anew(() => true)
  waits.go()
}

export const useProject = () => useQuery({ queryKey: ['project'], queryFn: () => call<Project>('project') })
export const useCheck = () =>
  useQuery({ queryKey: ['check'], queryFn: () => call<{ problem: string; scenarios: string[] }[]>('check') })
export const useStatus = () => useQuery({ queryKey: ['status'], queryFn: () => call<Status[]>('status') })
export const useRuns = () => useQuery({ queryKey: ['runs'], queryFn: () => call<Run[]>('runs') })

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
export const useFigures = () => useQuery({ queryKey: ['figures'], queryFn: () => call<(Table & { note: string }) | null>('figures') })

/**
 * One tile over the runs, with *cases* naming the runs that `scenario` tells apart where it is not every scenario.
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
export const useChangedBoard = (since: 'HEAD' | 'main', name: string, cases: string[]) =>
  useQuery({
    queryKey: ['changes', since, name, cases],
    queryFn: () => call<ChangedBoard>(`changes/${since}/${encodeURIComponent(name)}?${new URLSearchParams(cases.map((one) => ['scenario', one]))}`),
  })

/** How often the page of somebody who is not alone looks for what the others have done, in milliseconds. */
const OTHERS = 15_000
const together = () => (client.getQueryData<Project>(['project'])?.person ? OTHERS : false)

/** The drafts of the project, wherever this page is. Once the project has another commit, everything is read again. */
export const useDrafts = () =>
  useQuery({
    queryKey: ['drafts'],
    queryFn: async () => {
      const before = client.getQueryData<Besides>(['drafts'])
      const now = await call<Besides>('drafts', undefined, HOME)
      if (before && before.commit !== now.commit) void anew((key) => key !== 'drafts')
      return now
    },
    refetchInterval: together,
  })

/** The draft that this page is over, followed while an agent or somebody else works in it. What they write meanwhile is read again. */
export const useDraftHere = () =>
  useQuery({
    queryKey: ['draft'],
    queryFn: async () => {
      const before = client.getQueryData<Beside>(['draft'])
      const now = await call<Beside>(`drafts/${DRAFT}`, undefined, HOME)
      const work = ({ busy, files, commits }: Beside) => JSON.stringify([busy, files, commits.length])
      if (before && work(before) !== work(now)) void anew((key) => key !== 'draft')
      return now
    },
    enabled: DRAFT !== null,
    refetchInterval: (query) => (query.state.data?.busy ? 1_000 : together()),
  })

const told = <T, R = void>(send: (asked: T) => Promise<R>) =>
  useMutation({ mutationFn: send, onSettled: after(() => anew((key) => key === 'draft' || key === 'drafts')) })
const inDraft = <R>(what: string, body?: unknown, method = 'POST') => call<R>(`drafts/${DRAFT}${what}`, body === undefined ? { method } : post(body, method), HOME)
export const useStartDraft = () => told((asked: { name: string; about: string; along: boolean; task: string }) => call<Beside>('drafts', post(asked), HOME))
export const useDropDraft = () => useMutation({ mutationFn: () => inDraft<void>('?lost=true', undefined, 'DELETE') })
export const useCommit = () => told((text: string) => inDraft<Beside>('/commit', { text }))
export const usePropose = () => told((asked: { title: string; text: string }) => inDraft<{ pull: string | null; link: string | null; problem: string | null }>('/propose', asked))
export const useUpdate = () =>
  useMutation({ mutationFn: (keep: 'draft' | 'base' | null) => inDraft<Beside & { both: Record<string, string[]> }>('/update', { keep }), onSettled: after(() => refresh()) })
export const useAsk = () => told((text: string) => inDraft<Beside>('/agent', { text }))
export const useStop = () => told(() => inDraft<void>('/agent', undefined, 'DELETE'))

const dashboard = (name: string, chosen: URLSearchParams) => call<Dashboard>(`dashboards/${encodeURIComponent(name)}?${chosen}`)
const FIELDS = Object.keys(BLANK) as (keyof Tile)[]
/** A tile as a file has it, without the rows it came with. */
export const bare = (tile: Tile) => Object.fromEntries(FIELDS.map((field) => [field, tile[field]])) as unknown as Tile

/** What follows a change, unless nothing came back: then everything is read again once the server answers. */
const after = (then: () => Promise<unknown>) => (_: unknown, error: Error | null) => (error instanceof Silent ? undefined : then())

/** Everything that a file or a finished solve may have changed is read again. */
export const refresh = () => anew((key) => key !== 'jobs')
/** The same, done once what is *first* on screen is there. The rest asks every scenario again, which takes longer. */
const reread = (first: string) => {
  void anew((key) => key !== 'jobs' && key !== first)
  return anew((key) => key === first)
}

/** What a new file has to be told of *filters*. One that is there keeps its own. */
export const filed = ({ digest, filters }: Dashboard): Pick<Board, 'filters'> =>
  digest === null ? { filters: Object.fromEntries(filters.map(({ column, pick }) => [column, pick])) } : {}

export const useSaveBoard = () =>
  useMutation({ mutationFn: ({ name, board }: { name: string; board: Board }) => save(name, board), onSettled: after(() => reread('dashboard')) })
export const boardFile = (name: string) => `dashboards/${name}.yaml`
const save = (name: string, board: Board) => write<{ digest: string }>(`dashboards/${name}`, board)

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

export const useSaveScenario = () =>
  useMutation({
    mutationFn: ({ name, scenario }: { name: string; scenario: Project['scenarios'][string] }) => write<void>(`scenarios/${name}`, scenario),
    onSuccess: () => reread('project'),
  })

export const useDashboard = (name: string, chosen: URLSearchParams) =>
  useQuery({
    queryKey: ['dashboard', name, chosen.toString()],
    queryFn: () => dashboard(name, chosen),
    enabled: name !== '',
    placeholderData: (before, query) => (query?.queryKey[1] === name ? before : undefined),
  })

/** What makes each of *cases* differ from the first of them. */
export const useDifferences = (cases: string[]) =>
  useQuery({
    queryKey: ['differences', cases],
    queryFn: () => call<{ first: string | null; others: Record<string, { quantities: Move[]; prices: Move[] }> }>(`differences?${new URLSearchParams(cases.map((one) => ['case', one]))}`),
    enabled: cases.length > 0,
    placeholderData: (before) => before,
  })

export const useCompare = (one: string, other: string) =>
  useQuery({
    queryKey: ['compare', one, other],
    queryFn: () => call<Comparison>(`compare?${new URLSearchParams({ one, other })}`),
    enabled: one !== '' && other !== '',
  })

export const useModel = (scenario: string) =>
  useQuery({
    queryKey: ['model', scenario],
    queryFn: () => call<Model>(`model/${encodeURIComponent(scenario)}`),
    enabled: scenario !== '',
  })

/** `model.yaml` as it is written, before any patch. */
export interface Text extends Unsaved {
  text: string
}
export const useText = () => useQuery({ queryKey: ['text'], queryFn: () => call<Text>('model') })
export const useSaveText = () =>
  useMutation({ mutationFn: (typed: Text) => write<{ digest: string }>('model', typed), onSettled: after(() => reread('text')) })

export type Answer = Table & Pick<Drawing, 'places'> & { more: boolean; problem: string | null; labels: Labels }
export const useSelect = () =>
  useMutation({ mutationFn: (asked: { sql: string; tile: Tile | null }) => call<Answer>('query', post(asked)) })

export const useSolve = () =>
  useMutation({
    mutationFn: (asked: { scenario: string; levers: Record<string, Value> }[]) =>
      Promise.all(asked.map((one) => call<Job>('jobs', post(one)))),
    onSettled: after(() => anew((key) => key === 'jobs')),
  })

export const useCancel = () =>
  useMutation({
    mutationFn: (job: number) => call<void>(`jobs/${job}`, { method: 'DELETE' }),
    onSettled: after(() => anew((key) => key === 'jobs')),
  })
