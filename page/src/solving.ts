/** What a solve is asked for, as text: the call of specsolve, and the options that a person types. */
import type { Arguments, Select } from './api'

/** *value* as Python writes it. */
export function python(value: unknown): string {
  if (value === null) return 'None'
  if (typeof value === 'boolean') return value ? 'True' : 'False'
  if (typeof value === 'string') return `'${value.replaceAll('\\', '\\\\').replaceAll("'", "\\'")}'`
  if (Array.isArray(value)) return `[${value.map(python).join(', ')}]`
  if (typeof value === 'object') return `{${Object.entries(value as object).map(([key, one]) => `${python(key)}: ${python(one)}`).join(', ')}}`
  return Number.isNaN(value) ? '…' : String(value as number)
}

/** The call that solves with *these*, without what is said by saying nothing. */
export function called({ over, solver_name, solver_options, start }: Arguments): string {
  const named = (some: Record<string, unknown>) => Object.entries(some).filter(([, one]) => one !== undefined).map(([key, one]) => `${key}=${python(one)}`)
  const empty = (some: object | null | undefined) => (some && Object.keys(some).length > 0 ? some : undefined)
  const args = ['spec', 'sources']
  if (over) {
    const { each, dim, horizon, lookahead, carry, key_name } = over
    args.push(`sps.${each === 'label' ? 'EachLabel' : 'EachWindow'}(${[python(dim), ...named({ horizon, lookahead, carry: empty(carry), key_name })].join(', ')})`)
  }
  args.push(...named({ solver_name: solver_name === 'highs' ? undefined : solver_name, solver_options: empty(solver_options), start: over && start === null ? null : undefined }))
  return `sps.${over ? 'solve_over' : 'solve'}(${args.join(', ')})`
}

/** The *labels* that *some* name, each one label, or all from one to another as `first..last`, where a day is all of its times. */
export function picked(labels: string[], some: string[] | undefined): string[] {
  if (!some) return labels
  const found = new Set(some.flatMap((one) => {
    const [from, to = from] = one.split('..')
    const is = (end: string | undefined) => (label: string) => label === end || label.startsWith(`${end} `)
    return labels.slice(labels.findIndex(is(from)), labels.findLastIndex(is(to)) + 1)
  }))
  return labels.filter((one) => found.has(one))
}

/** How many windows of *sizes* labels, or of the one size, it takes for *many*, and `null` where no size is said. */
export function windows(sizes: number[], many: number): number | null {
  if (!sizes.every((size) => size > 0)) return null
  if (sizes.length === 1) return Math.ceil(many / sizes[0]!)
  return sizes.filter((_, at) => sizes.slice(0, at).reduce((sum, size) => sum + size, 0) < many).length
}

/** The *select* as it is typed on the command line. */
export const written = (select: Select) =>
  Object.entries(select).map(([dim, some]) => `${dim}=${some.join(',')}`).join(' ')

/** What a person means by the *text* of an option: a number or a yes or no where it reads as one. */
export function meant(text: string): string | number | boolean {
  const word = text.trim()
  if (/^(true|false)$/i.test(word)) return word.toLowerCase() === 'true'
  return word !== '' && Number.isFinite(+word) ? +word : word
}
