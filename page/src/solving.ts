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

/** The *select* as it is typed on the command line. */
export const written = (select: Select) =>
  Object.entries(select).map(([dim, some]) => `${dim}=${some.join(',')}`).join(' ')

/** What a person means by the *text* of an option: a number or a yes or no where it reads as one. */
export function meant(text: string): string | number | boolean {
  const word = text.trim()
  if (/^(true|false)$/i.test(word)) return word.toLowerCase() === 'true'
  return word !== '' && Number.isFinite(+word) ? +word : word
}
