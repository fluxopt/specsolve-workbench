/** Where the reader is, kept after the `#`: a link has the tab and all that was chosen on it, and Back undoes a choice. */
import { useSyncExternalStore } from 'react'

export const TABS = { boards: 'Boards', explore: 'Explore', review: 'Review', model: 'Model', sql: 'SQL' } as const
export type Tab = keyof typeof TABS
export interface Place {
  tab: Tab
  name: string
  asked: URLSearchParams
}
/** The draft that this page is over, or `null` where it is the project, and the way from here to the page of the project. A test reads this without a page. */
const path = globalThis.location?.pathname ?? ''
export const DRAFT = /\/drafts\/([^/]+)\/$/.exec(path)?.[1] ?? null
export const HOME = DRAFT ? '../../' : './'
/** Whether this is the list of projects and none of them, and the way from here to where the server starts. */
export const LIST = DRAFT === null && path.endsWith('/projects/')
export const TOP = LIST ? '../' : /\/projects\/[^/]+\/(drafts\/[^/]+\/)?$/.test(path) ? `${HOME}../../` : HOME

type Asked = URLSearchParams | Record<string, string | string[]>

const listeners = new Set<() => void>()
const subscribe = (onChange: () => void) => {
  listeners.add(onChange)
  window.addEventListener('hashchange', onChange)
  return () => {
    listeners.delete(onChange)
    window.removeEventListener('hashchange', onChange)
  }
}

/** The last place on each tab, so that a tab opens where it was left. */
const left = new Map<Tab, Place>()

export function usePlace(): Place {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash)
  const [path = '', query = ''] = hash.replace(/^#\/?/, '').split('?')
  const [tab = '', name = ''] = path.split('/')
  const place = { tab: tab in TABS ? (tab as Tab) : 'boards', name: decodeURIComponent(name), asked: new URLSearchParams(query) }
  left.set(place.tab, place)
  return place
}

export function link(tab: Tab, name = '', asked: Asked = {}): string {
  const query = asked instanceof URLSearchParams ? asked : params(asked)
  return `#/${tab}${name && `/${encodeURIComponent(name)}`}${query.size ? `?${query}` : ''}`
}

/** *asked* as parameters, a list as one for each of its labels. */
export function params(asked: Record<string, string | string[]>): URLSearchParams {
  return new URLSearchParams(Object.entries(asked).flatMap(([key, some]) => [some].flat().map((one) => [key, one])))
}

/** The parameters of *asked* with *key* saying *some*, and nothing where *some* is empty. */
export function said(asked: URLSearchParams, key: string, some: string[]): URLSearchParams {
  const next = new URLSearchParams(asked)
  next.delete(key)
  for (const one of some) next.append(key, one)
  return next
}

/** Another tab as it was left, with the *cases* that are ticked now, or with its own where none was. */
export function back(tab: Tab, cases: string[]): string {
  const was = left.get(tab)
  return link(tab, was?.name, said(was?.asked ?? new URLSearchParams(), 'case', cases))
}

/**
 * Go to a place. *quietly* leaves no step in the browser's history, as a slider should.
 *
 * The page is told at once. The browser's own event comes later, and what else a click has changed would be drawn
 * over the old place until then.
 */
export function go(to: string, quietly = false): void {
  if (quietly) window.location.replace(to)
  else window.location.hash = to
  for (const tell of listeners) tell()
}
