/** The call of specsolve that solves the project, as a form: which labels of each dimension and how they are solved, and then the solver. */
import { useState, type ReactNode } from 'react'

import { useSaveSolving, useSolve, useSolving, type Arguments, type Axis, type Select, type SolvedDimension, type Solving } from './api'
import { label as shown, quantity } from './format'
import { Dialog, Menu, Problems, Segment } from './parts'
import { callOf, labelsIn, parsed, selectText, windows } from './solving'
import { End, SEEN } from './Values'
import { useWorkspace } from './workspace'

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

/** How the labels of a dimension are solved: in one model, or cut by an axis, label by label or in windows. */
type Way = 'together' | Axis['each']

function Asking({ dimensions, close, ...read }: Solving & { close: () => void }) {
  const { await: awaits } = useWorkspace()
  const [{ digest, arguments: before }, setBefore] = useState(read)
  const [select, setSelect] = useState<Select>({})
  const [over, setOver] = useState(before.over)
  const [horizon, setHorizon] = useState([before.over?.horizon ?? []].flat().join(', '))
  const [name, setName] = useState(before.solver_name)
  const [options, setOptions] = useState(Object.entries(before.solver_options ?? {}).map(([key, value]) => ({ key, value, text: String(value) })))
  const [start, setStart] = useState(before.start)
  /** The one part that is unfolded: the solver, the other dimensions, or how one of all is solved. */
  const [open, setOpen] = useState<string | null>(null)
  const [isCode, setCode] = useState(false)
  const save = useSaveSolving()
  const solve = useSolve()

  const sizes = horizon.split(',').map(Number)
  const now: Arguments = {
    over: over?.each === 'window' ? { ...over, horizon: sizes.length === 1 ? sizes[0]! : sizes } : over,
    solver_name: name,
    solver_options: options.length ? Object.fromEntries(options.map(({ key, value }) => [key, value])) : null,
    start: over ? start : 'previous',
  }
  const changed = callOf(now) !== callOf(before)
  const some = ({ name: dim, labels }: SolvedDimension) => labelsIn(labels, select[dim])
  const along = dimensions.find((one) => one.name === over?.dim)
  const steps = !along ? 1 : over!.each === 'label' ? some(along).length : windows(sizes, some(along).length)

  const way = ({ name: dim }: SolvedDimension): Way => (over?.dim === dim ? over.each : 'together')
  const words = (dim: SolvedDimension) => ({ together: 'together', label: 'one by one', window: steps ? `in ${quantity(steps)} windows` : 'in windows' })[way(dim)]
  const go = ({ name: dim, ahead }: SolvedDimension, to: Way) => {
    const own = over?.dim === dim ? over : null
    if (to === 'together') return own && setOver(null)
    const [was, carry] = [before.over, own?.carry && { carry: own.carry }]
    setOver(!own && was?.dim === dim && was.each === to ? was : { each: to, dim, ...(to === 'window' && { lookahead: ahead }), ...carry })
  }
  const unsaid = over?.each === 'window' && !sizes.every((size) => Number.isInteger(size) && size > 0) ? how(over.dim) : options.some(({ key, text }) => !key || !text) ? 'solver' : null
  const submit = async () => {
    if (unsaid) return setOpen(unsaid)
    if (changed) setBefore({ ...(await save.mutateAsync({ digest, arguments: now })), arguments: now })
    for (const job of await solve.mutateAsync([select])) awaits(job)
    close()
  }

  const fold = (part: string) => ({ open: open === part, toggle: () => setOpen(open === part ? null : part) })
  const line = (dim: SolvedDimension, within: string | null = null) => {
    const on = way(dim)
    const { open: isOpen } = fold(how(dim.name))
    const others = ({ [dim.name]: _, ...rest }: Select) => rest
    return (
      <Dimension
        key={dim.name} of={dim} on={select[dim.name]} choose={(some) => setSelect({ ...others(select), ...(some && { [dim.name]: some }) })}
        words={words(dim)}
        open={isOpen} toggle={() => setOpen(isOpen ? within : how(dim.name))}
      >
        <Ways of={dim} on={on} go={(to) => go(dim, to)} many={some(dim).length} taken={over?.dim ?? null} />
        {on !== 'together' && <Along of={dim} over={over!} set={setOver} horizon={horizon} setHorizon={setHorizon} start={start} setStart={setStart} />}
      </Dimension>
    ) // prettier-ignore
  }
  const isFront = (one: SolvedDimension) => one.independent || one.ordered
  const others = dimensions.filter((one) => !isFront(one))
  const isOther = others.some((one) => open === how(one.name))
  const said = others.filter((one) => select[one.name] || way(one) !== 'together').map((one) => [one.name, select[one.name] ? part(one, select[one.name]) : null, way(one) === 'together' ? null : words(one)].filter(Boolean).join(' '))

  return (
    <form className="solve" onSubmit={(event) => (event.preventDefault(), void submit().catch(() => undefined))}>
      <div className="lines">{dimensions.filter(isFront).map((one) => line(one))}</div>
      {others.length > 0 && (
        <Fold title="Other dimensions" words={said.join(', ') || `all of ${others.map((one) => one.name).join(', ')}`} open={isOther || open === 'others'} toggle={() => setOpen(isOther || open === 'others' ? null : 'others')}>
          <p className="note">Their labels depend on each other, so a part of them is another model.</p>
          <div className="lines">{others.map((one) => line(one, 'others'))}</div>
        </Fold>
      )}
      <Fold title="Solver" words={[name, ...options.map(({ key, text }) => `${key}=${text}`)].join(', ')} {...fold('solver')}>
        <select aria-label="solver_name" value={name} onChange={(event) => setName(event.target.value)}>
          {[...new Set([...SOLVERS, before.solver_name])].map((one) => (
            <option key={one}>{one}</option>
          ))}
        </select>
        {options.map(({ key, text }, at) => {
          const put = (key: string, text: string) => setOptions(options.map((one, i) => (i === at ? { key, text, value: parsed(text) } : one)))
          return (
            <div key={at} className="option">
              <input aria-label={`Option ${at + 1}`} placeholder="time_limit" required autoFocus={!key} value={key} onChange={(event) => put(event.target.value, text)} />
              <input aria-label={`Value ${at + 1}`} placeholder="60" required value={text} onChange={(event) => put(key, event.target.value)} />
              <button type="button" aria-label={`Drop ${key || 'this one'}`} onClick={() => setOptions(options.filter((_, i) => i !== at))}>
                ×
              </button>
            </div>
          )
        })}
        <button type="button" className="plain" onClick={() => setOptions([...options, { key: '', value: '', text: '' }])}>
          Add an option
        </button>
      </Fold>
      <div className="foot">
        {isCode && (
          <>
            <pre aria-label="The call">{callOf(now)}</pre>
            {Object.keys(select).length > 0 && <p className="note">The sources have {selectText(select)} alone.</p>}
          </>
        )}
        {changed && (
          <p className="note">
            How it is solved goes into <code>solve.yaml</code> for every later solve too, so earlier runs are then out of date.
          </p>
        )}
        {Boolean(save.error ?? solve.error) && <Problems error={save.error ?? solve.error} />}
        <div className="act">
          <button className="btn go" disabled={save.isPending || solve.isPending}>
            {changed ? 'Save and solve' : 'Solve'}
          </button>
          <span className="note grow" role="status">
            {steps === 1 ? 'one solve' : steps ? `${quantity(steps)} solves` : 'a solve for each window'}
          </span>
          <button type="button" className="plain" aria-expanded={isCode} onClick={() => setCode(!isCode)}>
            Python
          </button>
        </div>
      </div>
    </form>
  )
}

/** The part of the form that says how *dim* is solved. */
const how = (dim: string) => `how ${dim}`

/** What *some* are of the labels of a dimension, in a few words. */
function part({ labels }: SolvedDimension, some: string[] | undefined): string {
  if (!some) return `all ${quantity(labels.length)}`
  return some.length < 3 ? some.map((one) => one.split('..').map((end) => shown(end)).join(' to ')).join(', ') : `${some.length} of ${quantity(labels.length)}`
}

interface Folding {
  title: string
  /** What is in it, while it is folded. */
  words: string
  open: boolean
  toggle: () => void
  children: ReactNode
}
const Fold = ({ title, words, open, toggle, children }: Folding) => (
  <div className="fold" role="group" aria-label={title}>
    <button type="button" className="folds" aria-expanded={open} onClick={toggle}>
      <b>{title}</b> <span>{words}</span>
    </button>
    {open && <div className="rows">{children}</div>}
  </div>
)

interface Dimensioned {
  of: SolvedDimension
  /** What is selected of it, and nothing for all of it. */
  on: string[] | undefined
  choose: (some: string[] | undefined) => void
  /** How it is solved, in a few words. */
  words: string
  open: boolean
  toggle: () => void
  children: ReactNode
}
/** A dimension on a line: which of its labels, and how they are solved, which is under it once it is asked for. */
function Dimension({ of, on, choose, words, open, toggle, children }: Dimensioned) {
  return (
    <div className="line" role="group" aria-label={of.name}>
      <b title={of.name}>{of.name}</b>
      <Menu className="which" name={`Which ${of.name}: ${part(of, on)}`} button={<span>{part(of, on)}</span>}>
        {() => (
          <div className="list" onKeyDown={(event) => event.key === 'Enter' && event.target instanceof HTMLInputElement && event.preventDefault()}>
            <div>
              <label>
                <input type="checkbox" checked={!on} onChange={() => choose(undefined)} />
                <span>all {quantity(of.labels.length)}</span>
              </label>
            </div>
            {of.ordered && of.labels.length > SEEN ? <Stretch of={of} on={on} choose={choose} /> : <Ticks of={of} on={on} choose={choose} />}
          </div>
        )}
      </Menu>
      <button type="button" className="folds" aria-label={`How ${of.name} is solved: ${words}`} aria-expanded={open} onClick={toggle}>
        <span>{words}</span>
      </button>
      {open && <div className="rows">{children}</div>}
    </div>
  )
}

type Chosen = Pick<Dimensioned, 'of' | 'on' | 'choose'>
/** A tick for each label. The first one is that label alone, and with every one or none it is all of them. */
function Ticks({ of: { labels }, on = [], choose }: Chosen) {
  const [find, setFind] = useState('')
  const flip = (one: string) => {
    const next = labels.filter((other) => on.includes(other) !== (other === one))
    choose(next.length === 0 || next.length === labels.length ? undefined : next)
  }
  return (
    <div>
      {labels.length > SEEN && <input type="search" aria-label="Find values" placeholder="Find values" value={find} onChange={(event) => setFind(event.target.value)} />}
      {labels.filter((one) => shown(one).toLowerCase().includes(find.trim().toLowerCase())).map((one) => (
        <div key={one}>
          <label>
            <input type="checkbox" checked={on.includes(one)} onChange={() => flip(one)} />
            <span>{shown(one)}</span>
          </label>
        </div>
      ))}
    </div>
  ) // prettier-ignore
}

/** The part of an ordered dimension from one label to another, and of times by their days. */
function Stretch({ of: { labels }, on, choose }: Chosen) {
  const isTime = /^\d{4}-\d\d-\d\d( |$)/.test(labels[0]!)
  const ends = isTime ? [...new Set(labels.map((one) => one.slice(0, 10)))] : labels
  const [first, last] = [ends[0]!, ends.at(-1)!]
  const [from, to = from] = on ? (on[0]!.split('..') as [string, string?]) : [first, last]
  const keep = (a: string, b: string) => choose(a === first && b === last ? undefined : [a === b ? a : `${a}..${b}`])
  const isPast = (a: string, b: string) => ends.indexOf(a) > ends.indexOf(b)
  const end = (name: string, on: string, pick: (one: string) => void) => (
    <label>
      {name}
      {isTime ? (
        <End name={name} kind="date" on={on} first={first} last={last} pick={pick} />
      ) : (
        <select aria-label={name} value={on} onChange={(event) => pick(event.target.value)}>
          {ends.map((one) => <option key={one} value={one}>{shown(one)}</option>)}
        </select>
      )}
    </label>
  ) // prettier-ignore
  return (
    <div className="stretch">
      {end('from', from, (one) => ((next) => keep(next, isPast(next, to) ? last : to))(isTime ? ends.find((day) => day >= one)! : one))}
      {end('to', to, (one) => ((next) => keep(isPast(from, next) ? first : from, next))(isTime ? ends.findLast((day) => day <= one)! : one))}
      {on && <p>{quantity(labelsIn(labels, on).length)} of {quantity(labels.length)}, solved as if nothing came before or after.</p>}
    </div>
  ) // prettier-ignore
}

/** The ways that a dimension can be solved, where there is a choice. *taken* is the one that a solve goes along already. */
function Ways({ of: { name, labels, ordered, tied, few, ahead }, on, go, many, taken }: { of: SolvedDimension; on: Way; go: (to: Way) => void; many: number; taken: string | null }) {
  const why = on !== 'together' ? null : taken ? `a solve goes along one dimension, and that is ${taken}` : tied
  const ways: [Way, string][] = [['together', 'Together']]
  if (on === 'label' || (!why && few && !ahead)) ways.push(['label', 'One by one'])
  if (ordered && !why) ways.push(['window', 'In windows'])
  return (
    <>
      {ways.length > 1 && <Segment name={`How ${name} is solved`} of={ways} on={on} pick={go} />}
      <p className="note">
        {on === 'together' ? `One solve for ${many === labels.length ? 'all' : `the ${quantity(many)}`} of them. If a part has no solution, then none has.` : `One ${on === 'label' ? name : 'window'} after another, in one archive.`}
      </p>
      {why && <p className="note">Only together: {why}.</p>}
    </>
  )
}

interface Going {
  of: SolvedDimension
  over: Axis
  set: (over: Axis) => void
  horizon: string
  setHorizon: (text: string) => void
  start: Arguments['start']
  setStart: (start: Arguments['start']) => void
}
/** The fields of the axis, by the names that specsolve has for them. What one solve hands the next is folded, as few need it. */
function Along({ of: { name, ahead, carries }, over, set, horizon, setHorizon, start, setStart }: Going) {
  const [open, setOpen] = useState(false)
  const carry = Object.entries(over.carry ?? {})
  const free = Object.entries(carries).flatMap(([parameter, some]) => (carry.some(([one]) => one === parameter) ? [] : some.map((variable) => [parameter, variable] as const)))
  const one = over.each === 'window' ? 'window' : name
  return (
    <>
      {over.each === 'window' && (
        <div className="axis">
          <label>
            horizon
            <input required autoFocus={!horizon} pattern="\s*[1-9]\d*\s*(,\s*[1-9]\d*\s*)*" title="How many labels each window keeps: one number for all, or one for each with commas between" placeholder="24" value={horizon} onChange={(event) => setHorizon(event.target.value)} />
          </label>
          <span className="note">labels that each window keeps</span>
          <label>
            lookahead
            <input type="number" required min={ahead} value={over.lookahead} onChange={(event) => set({ ...over, lookahead: +event.target.value })} />
          </label>
          <span className="note">more that it sees, and leaves to the next</span>
        </div>
      )}
      <Fold title={`From one ${one} to the next`} words={[...carry.map(([parameter, variable]) => `${parameter} from ${variable}`), ...(start ? [] : ['start=None'])].join(', ') || 'nothing'} open={open} toggle={() => setOpen(!open)}>
        {carry.map(([parameter, variable]) => (
          <div key={parameter} className="carried">
            <span>
              <b>{parameter}</b> is <b>{variable}</b> of the {one} before
            </span>
            <button type="button" aria-label={`Do not carry ${parameter}`} onClick={() => set({ ...over, carry: Object.fromEntries(carry.filter(([one]) => one !== parameter)) })}>
              ×
            </button>
          </div>
        ))}
        {free.length > 0 && (
          <select aria-label="carry" value="" onChange={(event) => (([parameter, variable]) => set({ ...over, carry: { ...over.carry, [parameter!]: variable! } }))(JSON.parse(event.target.value) as string[])}>
            <option value="">Carry a parameter…</option>
            {free.map((pair) => (
              <option key={pair.join()} value={JSON.stringify(pair)}>
                {pair[0]} from {pair[1]}
              </option>
            ))}
          </select>
        )}
        <div className="axis">
          <label>
            start
            <select value={start ?? ''} onChange={(event) => setStart(event.target.value ? 'previous' : null)}>
              <option value="previous">previous</option>
              <option value="">None</option>
            </select>
          </label>
          <span className="note">{start ? 'the solver goes on from the answer before' : 'the solver begins each anew'}</span>
        </div>
      </Fold>
    </>
  )
}
