/** The call of specsolve that solves the project, as a form: what of each dimension, along which axis, and with which solver. */
import { useState, type ReactNode } from 'react'

import { useSaveSolving, useSolve, useSolving, type Arguments, type Axis, type Choice, type Select, type Solving } from './api'
import { label as shown, quantity } from './format'
import { Dialog, Problems, Segment } from './parts'
import { called, meant, written } from './solving'
import { useWorkspace } from './workspace'

/** How many labels are there without a click on their dimension. */
const SHORT = 12
/** The solvers that specsolve can hand a model to. */
const SOLVERS = ['highs', 'gurobi', 'xpress']

export function SolveDialog({ close }: { close: () => void }) {
  const { data, error } = useSolving()
  return (
    <Dialog title="Solve" close={close}>
      {error && <Problems error={error} />}
      {!data && !error && <p className="note">Reading the sources…</p>}
      {data && <Asking {...data} close={close} />}
    </Dialog>
  )
}

/** How the labels of a dimension are solved: in one model, each in a solve of its own, or as the axis of every solve. */
type Way = 'together' | 'each' | 'axis'

function Asking({ dimensions, close, ...read }: Solving & { close: () => void }) {
  const { await: awaits } = useWorkspace()
  const [{ digest, arguments: before }, setBefore] = useState(read)
  const [select, setSelect] = useState<Select>({})
  const [each, setEach] = useState<string[]>([])
  const [over, setOver] = useState(before.over)
  const [horizon, setHorizon] = useState([before.over?.horizon ?? []].flat().join(', '))
  const [name, setName] = useState(before.solver_name)
  const [options, setOptions] = useState(Object.entries(before.solver_options ?? {}).map(([key, value]) => ({ key, value, text: String(value) })))
  const [start, setStart] = useState(before.start)
  const save = useSaveSolving()
  const solve = useSolve()

  const sizes = horizon.split(',').map(Number)
  const now: Arguments = {
    over: over?.each === 'window' ? { ...over, horizon: sizes.length === 1 ? sizes[0] || NaN : sizes } : over,
    solver_name: name,
    solver_options: options.some(({ key }) => key) ? Object.fromEntries(options.filter(({ key }) => key).map(({ key, value }) => [key, value])) : null,
    start: over ? start : 'previous',
  }
  const changed = called(now) !== called(before)
  const some = ({ name: dim, labels }: Choice) => select[dim] ?? labels
  const asked = dimensions.filter((one) => each.includes(one.name)).reduce((found, one) => found.flatMap((rest) => some(one).map((label) => ({ ...rest, [one.name]: [label] }))), [select])

  const pick = ({ name: dim, labels }: Choice, one: string) => {
    const { [dim]: on = [], ...rest } = select
    const next = labels.filter((other) => on.includes(other) !== (other === one))
    setSelect(next.length === 0 || next.length === labels.length ? rest : { ...rest, [dim]: next })
  }
  const way = ({ name: dim }: Choice): Way => (over?.dim === dim ? 'axis' : each.includes(dim) ? 'each' : 'together')
  const go = ({ name: dim, ahead }: Choice, to: Way) => {
    setEach([...each.filter((one) => one !== dim), ...(to === 'each' ? [dim] : [])])
    if (to === 'axis' && over?.dim !== dim) setOver({ each: 'window', dim, lookahead: ahead })
    if (to !== 'axis' && over?.dim === dim) setOver(null)
  }
  const submit = async () => {
    if (changed) setBefore({ ...(await save.mutateAsync({ digest, arguments: now })), arguments: now })
    for (const job of await solve.mutateAsync(asked)) awaits(job)
    close()
  }

  return (
    <form className="solve" onSubmit={(event) => (event.preventDefault(), void submit().catch(() => undefined))}>
      {dimensions.map((dim) => (
        <Dimension key={dim.name} of={dim} on={select[dim.name] ?? []} pick={(one) => pick(dim, one)} all={() => setSelect(({ [dim.name]: _, ...rest }) => rest)} open={way(dim) === 'axis'}>
          <Ways of={dim} on={way(dim)} go={(to) => go(dim, to)} taken={over && !dimensions.find((one) => one.name === over.dim)?.declared ? over.dim : null} />
          {over?.dim === dim.name && (
            <Along of={dim} many={some(dim).length || dim.count} over={over} set={setOver} horizon={horizon} setHorizon={setHorizon} start={start} setStart={setStart} />
          )}
        </Dimension>
      ))}
      <details role="group" aria-label="Solver">
        <summary>
          Solver <small>{[name, ...options.filter(({ key }) => key).map(({ key, text }) => `${key}=${text}`)].join(', ')}</small>
        </summary>
        <div className="rows">
          <Segment name="solver_name" of={[...new Set([...SOLVERS, before.solver_name])].map((one) => [one, one] as const)} on={name} pick={setName} />
          {[...options, { key: '', value: '', text: '' }].map(({ key, text }, at) => {
            const put = (key: string, text: string) => setOptions([...options.slice(0, at), ...(key || text ? [{ key, text, value: meant(text) }] : []), ...options.slice(at + 1)])
            return (
              <div key={at} className="pick">
                <input aria-label={`Option ${at + 1}`} placeholder="an option, such as time_limit" required={Boolean(text)} value={key} onChange={(event) => put(event.target.value, text)} />
                <input aria-label={`Value ${at + 1}`} placeholder="60" required={Boolean(key)} value={text} onChange={(event) => put(key, event.target.value)} />
              </div>
            )
          })}
        </div>
      </details>
      <pre aria-label="The call">{called(now)}</pre>
      <p className="note">
        {asked.length > 1 ? `${quantity(asked.length)} solves one after another, each with an answer of its own.` : over ? `One solve for each ${over.each === 'label' ? over.dim : `window of ${over.dim}`}, and one answer of them all.` : 'One solve. If a part of it has no solution, then none of it has.'}
        {Object.keys(select).length > 0 && ` The sources have ${written(select)} alone.`}
        {changed && (
          <>
            {' '}
            How it is solved goes into <code>solve.yaml</code> for every solve from now on, so what was solved before is out of date.
          </>
        )}
      </p>
      {Boolean(save.error ?? solve.error) && <Problems error={save.error ?? solve.error} />}
      <div className="act">
        <button className="btn go" disabled={save.isPending || solve.isPending}>
          {changed ? 'Save and solve' : 'Solve'}
          {asked.length > 1 && ` ${asked.length} times`}
        </button>
      </div>
    </form>
  )
}

interface Dimensioned {
  of: Choice
  on: string[]
  pick: (label: string) => void
  all: () => void
  open: boolean
  /** How its labels are solved. */
  children: ReactNode
}
/** One dimension: all of it, or the labels that are picked. */
function Dimension({ of: { name, labels, count: many }, on, pick, all, open, children }: Dimensioned) {
  return (
    <details open={open || labels.length <= SHORT} role="group" aria-label={name}>
      <summary>
        {name} <small>{on.length ? `${on.length} of ${quantity(many)}` : `all ${quantity(many)}`}</small>
      </summary>
      <div className="rows">
        {labels.length > 0 && (
          <div className="pick">
            <button type="button" className="toggle" aria-pressed={on.length === 0} onClick={all}>
              All
            </button>
            {labels.map((one) => (
              <button key={one} type="button" className="toggle" aria-pressed={on.includes(one)} onClick={() => pick(one)}>
                {shown(one)}
              </button>
            ))}
          </div>
        )}
        {children}
      </div>
    </details>
  )
}

/** The ways that a dimension can be solved. One that the model does not declare has the one that is there, and *taken* is such a one. */
function Ways({ of: { name, labels, declared, ordered, tied }, on, go, taken }: { of: Choice; on: Way; go: (to: Way) => void; taken: string | null }) {
  if (!declared) return <p className="note">The model has no {name}, so it is solved for one label after another.</p>
  const why = !ordered ? null : taken ? `a solve goes along one axis, and that is ${taken}` : tied
  const ways: [Way, string][] = [['together', 'Together']]
  if (labels.length > 0) ways.push(['each', 'Each on its own'])
  if (on === 'axis' || (ordered && !why)) ways.push(['axis', 'In windows'])
  return (
    <>
      {ways.length > 1 && <Segment name={`How ${name} is solved`} of={ways} on={on} pick={go} />}
      {why && <p className="note">It cannot be solved in windows: {why}.</p>}
    </>
  )
}

interface Going {
  of: Choice
  /** How many of its labels are solved. */
  many: number
  over: Axis
  set: (over: Axis) => void
  horizon: string
  setHorizon: (text: string) => void
  start: Arguments['start']
  setStart: (start: Arguments['start']) => void
}
/** The fields of the axis, by the names that specsolve has for them. */
function Along({ of: { name, ahead, carries }, many, over, set, horizon, setHorizon, start, setStart }: Going) {
  const carry = over.carry ?? {}
  const free = Object.entries(carries).flatMap(([parameter, some]) => (parameter in carry ? [] : some.map((variable) => [parameter, variable] as const)))
  const windows = /^\s*\d+\s*$/.test(horizon) && +horizon > 0 ? Math.ceil(many / +horizon) : null
  return (
    <div className="axis">
      {over.each === 'window' && (
        <>
          <label>
            horizon
            <input required pattern="\s*[1-9]\d*\s*(,\s*[1-9]\d*\s*)*" title="How many labels each window keeps: one number for all, or one for each with commas between" placeholder="24" value={horizon} onChange={(event) => setHorizon(event.target.value)} />
          </label>
          <span className="note">
            labels of {name} that each window keeps{windows ? `, so ${quantity(windows)} windows` : ''}
          </span>
          <label>
            lookahead
            <input type="number" required min={ahead} value={over.lookahead} onChange={(event) => set({ ...over, lookahead: +event.target.value })} />
          </label>
          <span className="note">more that it sees, and leaves to the next</span>
        </>
      )}
      {(free.length > 0 || Object.keys(carry).length > 0) && (
        <>
          <label>
            carry
            <select value="" onChange={(event) => (([parameter, variable]) => set({ ...over, carry: { ...carry, [parameter!]: variable! } }))(JSON.parse(event.target.value) as string[])}>
              <option value="">a parameter…</option>
              {free.map((pair) => (
                <option key={pair.join()} value={JSON.stringify(pair)}>
                  {pair[0]} from {pair[1]}
                </option>
              ))}
            </select>
          </label>
          <span className="pick">
            {Object.entries(carry).map(([parameter, variable]) => (
              <button key={parameter} type="button" className="toggle" aria-pressed title="Carry it no more" onClick={() => set({ ...over, carry: Object.fromEntries(Object.entries(carry).filter(([one]) => one !== parameter)) })}>
                {parameter} is {variable} of the one before ×
              </button>
            ))}
            {Object.keys(carry).length === 0 && <span className="note">that is a variable of the one before</span>}
          </span>
        </>
      )}
      <label>
        start
        <select value={start ?? ''} onChange={(event) => setStart(event.target.value ? 'previous' : null)}>
          <option value="previous">previous</option>
          <option value="">None</option>
        </select>
      </label>
      <span className="note">{start ? 'the solver goes on from the answer before' : 'the solver begins each anew'}</span>
    </div>
  )
}
