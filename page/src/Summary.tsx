/** What a dashboard says of the cases as a whole: their key figures, and what makes each of them differ from the reference. */
import type { ReactNode } from 'react'

import { useDifferences, type CaseDifferences, type EntryDifference, type InputDifference } from './api'
import { FigureTable } from './Explore'
import { change, inUnit, label, short } from './format'
import { Loading } from './parts'
import { link } from './place'
import { nameOf, paramsOf, viewOf } from './view'
import { figuresIn, useFigureRows, useWorkspace } from './workspace'

/** How many inputs, quantities and prices a case has here. The review has them all. */
const MOST = { inputs: 4, quantities: 4, prices: 2 }
/** What moves less than this part of the most there is in its unit is left to the review. */
const TRIFLE = 0.001

export function KeyFigures() {
  const { project } = useWorkspace()
  const table = useFigureRows()
  if (!table)
    return (
      <p className="note">
        Write a view with a row per {project.compared}, and name it as <code>figures</code> in <code>dashboards/overview.yaml</code>.
      </p>
    )
  return (
    <>
      <FigureTable table={table} />
      <p className="note aggregation">{table.note}</p>
    </>
  )
}

export function Differences() {
  const { cases } = useWorkspace()
  const { data, error, isPlaceholderData } = useDifferences(cases)
  if (error || !data) return <Loading error={error}>Comparing every number of the answers…</Loading>
  const others = Object.entries(data.others)
  if (data.reference === null || others.length === 0) return <p className="note">Tick another case on the left to see what makes it differ.</p>
  return (
    <div className={isPlaceholderData ? 'cards waiting' : 'cards'}>
      {others.map(([name, differences]) => (
        <Different key={name} name={name} reference={data.reference!} {...differences} />
      ))}
    </div>
  )
}

/** One case beside the reference: the inputs that differ, and the results that differ most. */
function Different({ name, reference, inputs, quantities, prices }: CaseDifferences & { name: string; reference: string }) {
  const { figures, allCases, project } = useWorkspace()
  const [figure] = figuresIn(figures)
  const [from, to] = [reference, name].map((one) => allCases.find((other) => other.name === one)?.figures?.[figure ?? ''])
  const largest = (some: EntryDifference[], most: number) => some.filter((one) => one.share >= TRIFLE).slice(0, most)
  const open = ({ tile }: EntryDifference) => {
    const { view, kept } = viewOf(tile, [], project.compared)
    return <a href={link('explore', '', paramsOf(view, kept, [reference, name]))}>{nameOf(tile.title)}</a>
  }
  return (
    <section className="card" aria-label={`${name} beside ${reference}`}>
      <h3>
        {name}
        {typeof from === 'number' && typeof to === 'number' && (
          <span>
            {figure!.replaceAll('_', ' ')} {change(from, to) || 'the same'}
          </span>
        )}
      </h3>
      <Inputs inputs={inputs} />
      {quantities.length + prices.length === 0 ? (
        <p>Every number is as in {reference}.</p>
      ) : (
        <>
          <EntryDifferences title="Quantities" differences={largest(quantities, MOST.quantities)} name={open} />
          <EntryDifferences title="Prices" differences={largest(prices, MOST.prices)} name={open} />
          <a className="plain" href={link('review', '', { since: 'cases', one: reference, other: name })}>
            All that differs
          </a>
        </>
      )}
    </section>
  )
}

/** The inputs that differ from those of the reference. */
function Inputs({ inputs }: { inputs: InputDifference[] }) {
  if (inputs.length === 0) return null
  return (
    <p className="sets">
      {inputs.slice(0, MOST.inputs).map((one) => (
        <span key={one.name}>
          {[one.name, ...Object.values(one.at).map((at) => label(at))].join(', ')} <InputChange {...one} />
        </span>
      ))}
      {inputs.length > MOST.inputs && <span>and {inputs.length - MOST.inputs} more</span>}
    </p>
  )
}

function InputChange({ before, after, times, rows, of }: InputDifference) {
  if (before !== null && after !== null)
    return (
      <>
        {short(before)} → <b>{short(after)}</b>
      </>
    )
  return <b>{times === null ? `in ${rows} of ${of} rows` : `× ${short(times)}`}</b>
}

interface EntryRows {
  title: string
  differences: EntryDifference[]
  name: (one: EntryDifference) => ReactNode
  picked?: EntryDifference | undefined
}
/** A row an entry: where it differs, from what to what, and how it is aggregated. */
export function EntryDifferences({ title, differences, name, picked }: EntryRows) {
  const { entries } = useWorkspace()
  if (differences.length === 0) return null
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label={title}>
      <table className="differences">
        <caption>{title}</caption>
        <tbody>
          {differences.map((one) => (
            <tr key={one.tile.title} aria-selected={picked && one === picked}>
              <th scope="row">
                {name(one)} {Object.values(one.at).map((at) => label(at)).join(', ')}
                <small>{entries.find(({ table }) => table === one.tile.title)?.description}</small>
              </th>
              <td>
                {number(one.before)} → <b>{number(one.after)}</b> <small>{inUnit(one.unit)}</small>
                {one.words && (
                  <small className="aggregation" title={one.aggregation}>
                    {one.words}
                  </small>
                )}
              </td>
              <td>{one.before !== null && one.after !== null && change(one.before, one.after)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const number = (value: number | null) => (value === null ? 'none' : short(value))
