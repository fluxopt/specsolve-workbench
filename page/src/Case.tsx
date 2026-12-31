/** One case up close, and what else to solve. */
import { useState } from 'react'

import { useLabels, useSolve, type Select } from './api'
import { label as shown, short, took, when } from './format'
import { Badge, Dialog, Problems, Segment } from './parts'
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

const WAYS = [['one', 'As one'], ['each', 'Each on its own']] as const

/** The model to solve, all of it or some labels of its dimensions. What is compared can be solved as one or label by label. */
export function SolveDialog({ close }: { close: () => void }) {
  const { project, await: awaits } = useWorkspace()
  const { by } = project
  const { data: labels, error } = useLabels()
  const [select, setSelect] = useState<Select>({})
  const [way, setWay] = useState<(typeof WAYS)[number][0]>('one')
  const solve = useSolve()
  const { [by]: compared, ...others } = labels ?? {}
  const some = select[by] ?? compared ?? []
  const each = way === 'each' && some.length > 1
  const pick = (dim: string, one: string) => {
    const { [dim]: before = [], ...rest } = select
    const next = labels![dim]!.filter((other) => before.includes(other) !== (other === one))
    setSelect(next.length === 0 || next.length === labels![dim]!.length ? rest : { ...rest, [dim]: next })
  }
  const all = (dim: string) => setSelect(({ [dim]: _, ...rest }) => rest)
  const submit = async () => {
    const jobs = await solve.mutateAsync(each ? some.map((one) => ({ ...select, [by]: [one] })) : [select])
    for (const job of jobs) awaits(job)
    close()
  }
  const part = (dim: string) => <Part key={dim} dim={dim} labels={labels![dim]!} on={select[dim] ?? []} pick={(one) => pick(dim, one)} all={() => all(dim)} />
  return (
    <Dialog title="Solve" close={close}>
      {error && <Problems error={error} />}
      {!labels && !error && <p className="note">Reading the data…</p>}
      <form className="solve" onSubmit={(event) => (event.preventDefault(), void submit().catch(() => undefined))}>
        {compared && part(by)}
        {some.length > 1 && (
          <div>
            <Segment of={WAYS} on={way} pick={setWay} name="How to solve them" />
            <p className="note">{each ? 'One solve after another, each with an answer of its own.' : 'One solve for all of them. If one has no solution, then none of them has.'}</p>
          </div>
        )}
        {Object.keys(others).length > 0 && (
          <details open={!compared}>
            <summary>Only a part of the model</summary>
            {Object.keys(others).map(part)}
          </details>
        )}
        {solve.error && <Problems error={solve.error} />}
        <div className="act">
          <button className="btn go" disabled={!labels || solve.isPending}>
            Solve{each && ` ${some.length} times`}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

/** One dimension: all of it, or the labels that are picked. */
function Part({ dim, labels, on, pick, all }: { dim: string; labels: string[]; on: string[]; pick: (label: string) => void; all: () => void }) {
  return (
    <div className="pick" role="group" aria-label={dim}>
      <span className="note">{dim}</span>
      <button type="button" className="toggle" aria-pressed={on.length === 0} onClick={all}>
        All
      </button>
      {labels.map((one) => (
        <button key={one} type="button" className="toggle" aria-pressed={on.includes(one)} onClick={() => pick(one)}>
          {shown(one)}
        </button>
      ))}
    </div>
  )
}
