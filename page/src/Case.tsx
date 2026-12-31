/** One case up close, and what else to solve. */
import { useState, type ReactNode } from 'react'

import { useSolve, useSolving, type Axis, type Select } from './api'
import { label as shown, short, took, when } from './format'
import { Badge, Dialog, Problems } from './parts'
import { link } from './place'
import { asking, figuresIn, isAnswered, useWorkspace, type Case } from './workspace'

export function CaseDialog({ of, close }: { of: Case; close: () => void }) {
  const { known, figures } = useWorkspace()
  const solve = useSolve()
  const against = known.find((one) => one.name !== of.name && isAnswered(one))
  return (
    <Dialog title={of.name} close={close}>
      <Badge of={of} />
      {of.job?.state === 'running' && <p className="note">It has been solving for {took(of.job.started!, null)}.</p>}
      {of.job?.error && <Problems error={of.job.error} />}
      {of.problems.length > 0 && <Problems error={of.problems.join('\n')} />}
      <dl className="facts">
        {!of.own && Object.keys(of.select).length > 0 && (
          <>
            <dt>Solved for</dt>
            <dd>
              {Object.entries(of.select).map(([dim, some]) => (
                <code key={dim}>
                  {dim}: {some.join(', ')}
                </code>
              ))}
            </dd>
          </>
        )}
        {of.together > 1 && (
          <>
            <dt>Solved</dt>
            <dd>as one with {of.together === 2 ? 'one other' : `${of.together - 1} others`}</dd>
          </>
        )}
        {of.figures &&
          figuresIn(figures).map((name) => (
            <div key={name} className="contents">
              <dt>{name.replaceAll('_', ' ')}</dt>
              <dd>{typeof of.figures![name] === 'number' ? short(of.figures![name]) : '–'}</dd>
            </div>
          ))}
        {of.run && (
          <>
            <dt>{of.given ? 'Archive' : 'Run'}</dt>
            <dd>
              <code>{of.run.split('/')[0]}</code> {of.at && when(of.at)}
            </dd>
          </>
        )}
      </dl>
      {of.conflict && (
        <>
          <h3>What excludes a solution</h3>
          <pre>{of.conflict}</pre>
        </>
      )}
      <div className="act">
        {!of.job && (of.state === 'unsolved' || of.state === 'changed') && (
          <button className="btn go" onClick={() => (solve.mutate(asking([of])), close())}>
            Solve
          </button>
        )}
        {against && isAnswered(of) && (
          <a className="btn" href={link('review', '', { since: 'cases', one: against.name, other: of.name })} onClick={close}>
            Compare with {against.name}
          </a>
        )}
      </div>
    </Dialog>
  )
}

/** How many labels are there without a click on their dimension. */
const SHORT = 12

/** The model to solve. Every dimension is solved whole, at the labels that are picked, or label by label. */
export function SolveDialog({ close }: { close: () => void }) {
  const { await: awaits } = useWorkspace()
  const { data, error } = useSolving()
  const [select, setSelect] = useState<Select>({})
  const [each, setEach] = useState<string[]>([])
  const solve = useSolve()
  const { labels = {}, over = null } = data ?? {}
  const dims = [...new Set([...Object.keys(labels), ...(over ? [over.dim] : [])])]
  const some = (dim: string) => select[dim] ?? labels[dim]!
  const pick = (dim: string, one: string) => {
    const { [dim]: before = [], ...rest } = select
    const next = labels[dim]!.filter((other) => before.includes(other) !== (other === one))
    setSelect(next.length === 0 || next.length === labels[dim]!.length ? rest : { ...rest, [dim]: next })
  }
  const all = (dim: string) => setSelect(({ [dim]: _, ...rest }) => rest)
  const split = (dim: string) => setEach(each.includes(dim) ? each.filter((one) => one !== dim) : [...each, dim])
  const asked = each.reduce((found, dim) => found.flatMap((one) => some(dim).map((label) => ({ ...one, [dim]: [label] }))), [select])
  const submit = async () => {
    const jobs = await solve.mutateAsync(asked)
    for (const job of jobs) awaits(job)
    close()
  }
  return (
    <Dialog title="Solve" close={close}>
      {error && <Problems error={error} />}
      {!data && !error && <p className="note">Reading the data…</p>}
      <form className="solve" onSubmit={(event) => (event.preventDefault(), void submit().catch(() => undefined))}>
        {dims.map((dim) => (
          <Part key={dim} dim={dim} labels={labels[dim] ?? []} on={select[dim] ?? []} pick={(one) => pick(dim, one)} all={() => all(dim)}>
            {over?.dim === dim ? (
              <Along over={over} close={close} />
            ) : (
              <label>
                <input type="checkbox" checked={each.includes(dim)} onChange={() => split(dim)} /> each on its own
              </label>
            )}
          </Part>
        ))}
        {data && <p className="note">{asked.length > 1 ? `${asked.length} solves one after another, each with an answer of its own.` : 'One solve. If a part of it has no solution, then none of it has.'}</p>}
        {solve.error && <Problems error={solve.error} />}
        <div className="act">
          <button className="btn go" disabled={!data || solve.isPending}>
            Solve{asked.length > 1 && ` ${asked.length} times`}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

interface Parts {
  dim: string
  labels: string[]
  on: string[]
  pick: (label: string) => void
  all: () => void
  /** How its labels are solved. */
  children: ReactNode
}
/** One dimension: all of it, or the labels that are picked. */
function Part({ dim, labels, on, pick, all, children }: Parts) {
  return (
    <details open={labels.length <= SHORT} role="group" aria-label={dim}>
      <summary>
        {dim} {labels.length > 0 && <small>{on.length ? `${on.length} of ${labels.length}` : `all ${labels.length}`}</small>}
      </summary>
      <div className="pick">
        {labels.length > 0 && (
          <button type="button" className="toggle" aria-pressed={on.length === 0} onClick={all}>
            All
          </button>
        )}
        {labels.map((one) => (
          <button key={one} type="button" className="toggle" aria-pressed={on.includes(one)} onClick={() => pick(one)}>
            {shown(one)}
          </button>
        ))}
        {children}
      </div>
    </details>
  )
}

/** How the model itself goes along a dimension, which is up to its file and the same for every solve. */
function Along({ over: { each, horizon, lookahead, carry }, close }: { over: Axis; close: () => void }) {
  const steps = each === 'label' ? 'one label after another' : `in windows of ${[horizon].flat().join(', ')}${lookahead ? ` that look ${lookahead} ahead` : ''}`
  const taken = Object.entries(carry ?? {}).map(([parameter, variable]) => `${parameter} is ${variable} of the one before`)
  return (
    <span className="note">
      {[steps, ...taken].join(', ')}.{' '}
      <a className="plain" href={link('model', '', { as: 'files', file: 'solve.yaml' })} onClick={close}>
        Change in solve.yaml
      </a>
    </span>
  )
}
