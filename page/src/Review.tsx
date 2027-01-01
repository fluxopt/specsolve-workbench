/** A change, as the files it is and as what it does to the results. */
import { useState } from 'react'

import { Panel } from './Draft'
import { dashboardFile, useChanges, useCompare, useSolve, useTile, type CaseAnswer, type Changes, type Comparison, type EntryDifference, type Row, type Since, type Table } from './api'
import { DataTable } from './DataTable'
import { Drawing, FigureTable } from './Explore'
import { plural } from './format'
import { Loading, Problems, Segment } from './parts'
import { DRAFT, go, link, withParam } from './place'
import { ChangedDashboards } from './ChangedDashboard'
import { EntryDifferences } from './Summary'
import { arranged, held, nameOf, tileOf } from './view'
import { selectsOf, useWorkspace } from './workspace'

type Reviewed = Since | 'cases'
const MOST = 8

export function Review() {
  const { place } = useWorkspace()
  const { data, error } = useChanges('HEAD')
  const asked = place.params.get('since')
  const usual = DRAFT ? 'main' : 'HEAD'
  const since: Reviewed = asked === 'main' || asked === 'cases' || (asked === 'HEAD' && data) ? asked : data === null ? 'cases' : usual
  const of = [
    ...(DRAFT ? [['main', 'This draft'] as const] : []),
    ...(data && (!DRAFT || data.files.length > 0 || since === 'HEAD') ? [['HEAD', 'Not committed'] as const] : []),
    ...(data?.branch && !DRAFT ? [['main', 'This branch'] as const] : []),
    ['cases', 'Two cases'] as const,
  ]
  return (
    <>
      <Panel />
      <div className="head">
        <div>
          <h1>Review</h1>
          <p className="lede">{since === 'cases' ? 'What makes two cases differ, and what comes of it.' : 'What a change writes, and what it does to the results and the charts.'}</p>
        </div>
        <Segment of={of} on={since} pick={(one) => go(link('review', '', { since: one, case: place.params.getAll('case') }))} name="What to review" />
      </div>
      {error && <Problems error={error} />}
      {since === 'cases' ? <TwoCases /> : <Changed since={since} />}
    </>
  )
}

function Changed({ since }: { since: Since }) {
  const { place } = useWorkspace()
  const { data, error } = useChanges(since)
  if (error || data === undefined) return <Loading error={error}>Asking every case as it was and as it is…</Loading>
  if (data === null) return <p>The project folder is not in a git repository, so there is nothing to compare it with.</p>
  if (data.files.length === 0)
    return (
      <p>
        {DRAFT && since === 'main' ? 'This draft changes nothing yet. Every' : 'Every'} file is as it was at commit <code>{data.commit}</code>.
      </p>
    )
  const drawn = data.dashboards.map(dashboardFile)
  const picked = data.cases.find((one) => one.case === place.params.get('of')) ?? data.cases.find((one) => isSolved(one.now)) ?? data.cases[0]
  return (
    <>
      <div className="two">
        <section aria-label="What it writes">
          <h2>
            What it writes <small>since {data.commit}</small>
          </h2>
          {data.files.map((file) => (
            <details key={file.path} className="file" open={data.files.length <= 6 && !drawn.includes(file.path)}>
              <summary>
                <code>{file.path}</code> <small>{file.state}</small>
              </summary>
              <Diff lines={file.diff} />
              {file.more > 0 && <p className="note">{file.more} more lines.</p>}
            </details>
          ))}
        </section>
        <section aria-label="What it does">
          <h2>What it does</h2>
          {!picked ? (
            <p>It changes no question, so every result stays as it is.</p>
          ) : (
            <>
              {data.cases.length > 1 && (
                <Segment
                  of={data.cases.map((one) => [one.case, one.case] as const)}
                  on={picked.case}
                  pick={(one) => go(link('review', '', withParam(place.params, 'of', [one])))}
                  name="Case"
                />
              )}
              <ChangedCase key={picked.case} {...picked} />
            </>
          )}
        </section>
      </div>
      <ChangedDashboards dashboards={data.dashboards} since={since} />
    </>
  )
}

const isSolved = (answer: CaseAnswer | null): answer is { run: string } => answer !== null && 'run' in answer && answer.run !== null

/** What a changed case comes to: beside what it was, or for a new one, beside another of the project. */
function ChangedCase({ case: name, state, before, now }: Changes['cases'][number]) {
  const { allCases } = useWorkspace()
  const solve = useSolve()
  if (state === 'removed') return <p>{name} is removed.</p>
  if (now && 'problems' in now) return <Problems error={now.problems.join('\n')} />
  const other = allCases.find((one) => one.own && one.name !== name && one.answered)
  if (!isSolved(now))
    return (
      <div className="notice">
        <span className="grow">
          <b>{name}</b> is {state === 'added' ? 'new' : 'changed'}, and has no answer yet.
        </span>
        <button className="btn go" onClick={() => solve.mutate(selectsOf(allCases.filter((one) => one.name === name)))}>
          Solve {name}
        </button>
      </div>
    )
  if (state === 'changed' && isSolved(before)) return <Difference one={before.run} other={now.run} names={['before', 'now']} />
  return (
    <>
      <p className="note">
        {state === 'added' ? `${name} is new` : `${name} was not solved as it was before`}
        {other ? `, so it is beside ${other.name}.` : ', and there is no other case to put it beside.'}
      </p>
      {other && <Difference one={other.name} other={now.run} names={[other.name, name]} />}
    </>
  )
}

function TwoCases() {
  const { place, allCases, cases } = useWorkspace()
  const names = allCases.filter((one) => one.run).map((one) => one.name)
  const one = place.params.get('one') || cases[0] || names[0] || ''
  const other = place.params.get('other') || cases.find((name) => name !== one) || names.find((name) => name !== one) || ''
  if (names.length < 2) return <p>Solve two cases first.</p>
  const pick = (side: 'one' | 'other') => (
    <select aria-label={side === 'one' ? 'From' : 'To'} value={side === 'one' ? one : other} onChange={(event) => go(link('review', '', { since: 'cases', one, other, [side]: event.target.value }))}>
      {names.map((name) => (
        <option key={name}>{name}</option>
      ))}
    </select>
  )
  return (
    <>
      <div className="act">
        {pick('one')} <span className="note">beside</span> {pick('other')}
      </div>
      {one === other ? <p>That is one case twice.</p> : <Difference key={`${one}|${other}`} one={one} other={other} names={[one, other]} wide />}
    </>
  )
}

interface Compared {
  /** A case or a run, for each side. */
  one: string
  other: string
  names: [string, string]
  /** Whether there is room for the question beside its answer. */
  wide?: boolean
}

function Difference({ one, other, names, wide }: Compared) {
  const { data, error } = useCompare(one, other)
  if (error || !data) return <Loading error={error}>Comparing the two runs…</Loading>
  if (data.runs[0] === data.runs[1]) return <p>Both ask the same question, so they are one run with one answer.</p>
  return (
    <div className={wide ? 'two' : undefined}>
      {wide && (
        <section aria-label="What is asked">
          <h2>What is asked</h2>
          <Asked data={data} names={names} />
        </section>
      )}
      <section aria-label="What comes of it">
        {wide && <h2>What comes of it</h2>}
        <Answer data={data} names={names} />
        {!wide && Object.keys(data.sources).length > 0 && (
          <>
            <h3>The sources that differ</h3>
            <Inputs data={data} names={names} />
          </>
        )}
      </section>
    </div>
  )
}

function Answer({ data, names }: { data: Comparison; names: [string, string] }) {
  const { project: { compared } } = useWorkspace()
  const [picked, setPicked] = useState(data.quantities[0] ?? data.prices[0])
  const [all, setAll] = useState(false)
  const ended = data.records.rows.flatMap((row) => [row.termination_condition, row.termination_condition_other]).filter((one) => one !== undefined && one !== 'optimal')
  if (!data.answered.every(Boolean)) return <p>One of them has no answer: {String(ended[0])}. Its case on the left says why.</p>
  if (!picked) return <p>Every number of the answer is the same.</p>
  const shown = (some: EntryDifference[]) => (all ? some : some.slice(0, MOST))
  const more = Math.max(data.quantities.length, data.prices.length) > MOST && !all
  const [one, other] = names
  const name = (one: EntryDifference) => (
    <button className="plain" aria-pressed={one === picked} onClick={() => setPicked(one)}>
      {nameOf(one.tile.title)}
    </button>
  )
  return (
    <>
      {data.figures && <FigureTable table={{ ...data.figures, rows: ['one', 'other'].flatMap((side) => data.figures!.rows.filter((row) => row[compared] === side)) }} names={{ one, other }} />}
      <h3>
        What differs <small>from {one} to {other}, most first</small>
      </h3>
      <EntryDifferences title="Quantities" differences={shown(data.quantities)} name={name} picked={picked} />
      <EntryDifferences title="Prices" differences={shown(data.prices)} name={name} picked={picked} />
      {more && (
        <button className="plain" onClick={() => setAll(true)}>
          Show all {data.quantities.length + data.prices.length}
        </button>
      )}
      <PickedEntry picked={picked} runs={data.runs} names={names} />
    </>
  )
}

/** The entry that is picked, of both runs: its usual view, at the label where it differs. */
function PickedEntry({ picked, runs, names }: { picked: EntryDifference; runs: [string, string]; names: [string, string] }) {
  const { entries, dims, linkTo, allCases, project: { compared } } = useWorkspace()
  const entry = entries.find((one) => one.table === picked.tile.title)
  const scope = entry && { entry, dims, compared, cases: names, keep: {}, range: {} }
  const view = scope && Object.entries(picked.at).reduce((view, [dim, one]) => held(view, dim, String(one), scope), arranged(scope))
  const { data } = useTile(scope && view ? tileOf(view, scope) : null, { [names[0]]: runs[0], [names[1]]: runs[1] })
  if (!entry || !data) return null
  const areCases = names.every((name) => allCases.some((one) => one.name === name))
  return (
    <>
      <div className="head">
        <h3>
          {nameOf(entry.table)}, {entry.description}
          {Object.entries(view!.at).map(([dim, one]) => <small key={dim}> {dim} {one}</small>)}
        </h3>
        {areCases && (
          <a className="btn" href={linkTo(entry.table, names)}>
            Explore
          </a>
        )}
      </div>
      <Drawing shown={data} labels={data.labels} height={230} />
    </>
  )
}

function Asked({ data, names }: { data: Comparison; names: [string, string] }) {
  return (
    <>
      {data.spec.length > 0 && (
        <>
          <h3>The model</h3>
          <Diff lines={data.spec.slice(2)} />
        </>
      )}
      {Object.keys(data.sources).length > 0 && <h3>The sources</h3>}
      <Inputs data={data} names={names} />
    </>
  )
}

function Inputs({ data, names }: { data: Comparison; names: [string, string] }) {
  return Object.entries(data.sources).map(([name, rows]) => (
    <details key={name} className="file">
      <summary>
        <code>{name}</code> <small>{rows === null ? 'only one of them has it' : `${plural(rows.height, 'row')} ${rows.height === 1 ? 'differs' : 'differ'}`}</small>
      </summary>
      {rows && <DataTable table={sideBySide(rows, names)} caption={name} />}
    </details>
  ))
}

/** *table* with its two columns of values last, each headed by whose they are. */
function sideBySide(table: Table, names: [string, string]): Table {
  const values = new Map([['value', names[0]], ['value_other', names[1]]].filter(([name]) => name! in table.columns) as [string, string][])
  const columns = [...Object.keys(table.columns).filter((name) => !values.has(name)), ...values.keys()]
  const renamed = (row: Row) => Object.fromEntries(columns.map((name) => [values.get(name) ?? name, row[name] ?? null]))
  return { columns: Object.fromEntries(columns.map((name) => [values.get(name) ?? name, table.columns[name]!])), rows: table.rows.map(renamed) }
}

function Diff({ lines }: { lines: string[] }) {
  return (
    <pre className="diff">
      {lines.map((line, at) => (
        <div key={at} className={line.startsWith('+') ? 'added' : line.startsWith('-') ? 'removed' : line.startsWith('@@') ? 'hunk' : undefined}>
          {line || ' '}
        </div>
      ))}
    </pre>
  )
}
