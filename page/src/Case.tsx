/** One case up close. */
import { useSolve } from './api'
import { short, took, when } from './format'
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
