/** The colour of a label in a legend, and the panel in which it gets another one on every chart, or all of its dimension another scale. */
import { Fragment, use, useMemo, useState, type ReactNode } from 'react'

import { useRecolor, useRescale, type Cell } from './api'
import { listing, ProjectContext } from './chart'
import { alike, hexOf, HUES, paint, sample, SCALES, SHADES, wordsOf, type Kind } from './colours'
import { Menu, Problems, Segment } from './parts'

interface Recoloring {
  /** What it is the colour of, as `colors.yaml` has it and as the chart prints it. */
  label: string
  words: string
  /** The column of `colors.yaml` that it is in, and the one of the chart. */
  column: string
  chart: string
  /** How many labels of the chart are in *column*. */
  size: number
  /** The colour of each label of the chart. One that is not there is grey. */
  colors: [Cell, string][]
}

export function Recolor({ children, ...of }: Recoloring & { children: ReactNode }) {
  return (
    <Menu button={children} className="hue" name={`Colour of ${of.words}`} title={`Change the colour of ${of.words}`}>
      {() => <Panel {...of} />}
    </Menu>
  )
}

const isStep = (color: string) => color.includes('/')
const isCode = (color: string | undefined) => color?.startsWith('#') ?? false

function Panel(of: Recoloring) {
  const [all, setAll] = useState(false)
  const said = use(ProjectContext).colored
  const now = Object.hasOwn(said, of.column) ? said[of.column]! : null
  return (
    <div className="recolor">
      <Segment name="What to colour" of={[['one', of.words], ['all', `all of ${of.column}`]]} on={all ? 'all' : 'one'} pick={(one) => setAll(one === 'all')} />
      {all ? <Scales {...of} now={now} /> : <Colours {...of} isNamed={now !== null && Object.hasOwn(now.named, of.label)} codes={Object.values(said).flatMap((one) => Object.values(one.named)).filter(isCode)} />}
    </div>
  )
}

/** Every colour that one label can have. */
function Colours({ label, words, column, chart, colors, isNamed, codes }: Recoloring & { isNamed: boolean; codes: string[] }) {
  const save = useRecolor()
  const shown = Object.fromEntries(colors.map(([one, hue]) => [String(one), hue]))
  const mine = shown[label]
  const [typed, type] = useState(isCode(mine) ? mine! : '')
  const code = `#${typed.trim().replace('#', '').toLowerCase()}`
  const isWhole = /^#[0-9a-f]{6}$/.test(code)
  const give = (color: string | null) => save.mutate({ column, label, color, chart, shown })
  const back = mine === undefined ? 'grey' : isStep(mine) ? 'another colour' : mine
  const what = (hue: string) => {
    const other = hue === 'grey' ? undefined : Object.keys(shown).find((one) => one !== label && shown[one] === hue)
    return other === undefined ? hue : `${hue}, and ${other} gets ${back}`
  }
  const swatch = (hue: string) => <button key={hue} type="button" aria-label={hue} aria-pressed={mine === hue} title={what(hue)} style={{ background: paint(hue) }} onClick={() => give(hue)} />
  return (
    <>
      <div className="hues" role="group" aria-label={`Colours for ${words}`}>
        {SHADES.flatMap((shade) => HUES.map((hue) => swatch(shade + hue)))}
      </div>
      <form onSubmit={(event) => (event.preventDefault(), isWhole && give(code))}>
        <label>
          Your own
          <input value={typed} placeholder="#7a5230" spellCheck={false} maxLength={7} onChange={(event) => type(event.target.value)} />
        </label>
        <input type="color" aria-label="Your own, from a picker" value={isWhole ? code : hexOf(mine)} onChange={(event) => type(event.target.value)} />
        <button className="btn" disabled={!isWhole}>Use</button>
      </form>
      {codes.length > 0 && (
        <div className="hues" role="group" aria-label="Your own, used already">
          {[...new Set(codes)].map(swatch)}
        </div>
      )}
      <Alike label={label} colors={colors} />
      {isNamed && (
        <button type="button" onClick={() => give(null)}>
          Automatic
          <small>for {words} alone</small>
        </button>
      )}
      {save.error && <Problems error={save.error} />}
    </>
  )
}

/** Which labels are hard to tell from *label*, unless both are steps of a scale, which are next to each other on purpose. */
function Alike({ label, colors }: Pick<Recoloring, 'label' | 'colors'>) {
  const { mine, ...found } = useMemo(() => {
    const mine = colors.find(([one]) => String(one) === label)?.[1]
    const others = mine === undefined ? [] : colors.filter(([one, hue]) => String(one) !== label && !(isStep(hue) && isStep(mine)))
    const to = (whom: 'all' | 'some') => others.filter(([, hue]) => alike(mine!, hue) === whom).map(([one]) => String(one))
    return { mine, all: to('all'), some: to('some') }
  }, [label, colors])
  if (!mine || found.all.length + found.some.length === 0) return null
  return (
    <p className="alike" role="status">
      {found.all.length > 0 && <>It is hard to tell from {listing(found.all)}. </>}
      {found.some.length > 0 && <>Some colour-blind people cannot tell it from {listing(found.some)}.</>}
    </p>
  )
}

/** The scales that most charts need, before all others. */
const COMMON = ['distinct', 'blues', 'greens', 'oranges', 'purples', 'reds', 'greys', 'viridis', 'cividis', 'tableau10']
/** What can be looked through, each with the kinds of scales that it has. */
const SHELVES: Record<string, Kind[]> = {
  Common: [],
  Ordered: ['Light to dark', 'Through several colours'],
  'Two-sided': ['Out from the middle'],
  Round: ['Round, for hours or months'],
  Distinct: ['A few colours'],
}
/** Every kind, with its scales by the alphabet. */
const KINDS = Object.entries(SHELVES).flatMap(([shelf, kinds]) => kinds.map((kind) => ({ shelf, kind, scales: kind === 'A few colours' ? ['distinct', ...SCALES[kind]] : SCALES[kind].toSorted() })))
/** How many steps a scale shows of itself at most. */
const MOST = 12

/** Every scale that all labels of a column can have. */
function Scales({ column, size, now, colors }: Recoloring & { now: { named: Record<string, string>; scale: string | null } | null }) {
  const save = useRescale()
  const mine = now?.scale ?? null
  const [shelf, open] = useState(() => (mine === null || COMMON.includes(mine) ? 'Common' : KINDS.find(({ scales }) => scales.includes(mine))!.shelf))
  const [sought, seek] = useState('')
  const words = sought.toLowerCase().split(/\s+/).filter(Boolean)
  const give = (scale: string | null) => save.mutate({ column, scale })
  const row = (scale: string | null, steps: string[] | null) => (
    <button key={scale} type="button" aria-pressed={scale === null ? now === null : mine === scale} onClick={() => give(scale)}>
      {scale ?? 'automatic'}
      {steps ? <span>{steps.map((one, at) => <i key={at} style={{ background: one }} />)}</span> : <small>chosen by the workbench</small>}
    </button>
  )
  const rowOf = (scale: string) => row(scale, sample(scale, Math.min(MOST, Math.max(2, size))))
  const isSought = (scale: string, about: string) => words.every((word) => `${wordsOf(scale)} ${about}`.toLowerCase().includes(word))
  const found = words.length > 0 ? KINDS.map((one) => ({ ...one, scales: one.scales.filter((scale) => isSought(scale, `${one.shelf} ${one.kind}`)) })) : KINDS.filter((one) => one.shelf === shelf)
  return (
    <>
      <input type="search" aria-label="Search the scales" placeholder="Search: viridis, blue, hours…" value={sought} onChange={(event) => seek(event.target.value)} />
      <Segment name="Kind of scale" of={Object.keys(SHELVES).map((one) => [one, one] as const)} on={words.length > 0 ? '' : shelf} pick={(one) => (open(one), seek(''))} />
      <div className="scales" role="group" aria-label={`Scales for ${column}`}>
        {words.length === 0 && shelf === 'Common' && (
          <>
            {row(null, now === null ? colors.slice(0, MOST).map(([, hue]) => paint(hue)) : null)}
            {COMMON.map(rowOf)}
          </>
        )}
        {found.map(({ kind, scales }) => scales.length > 0 && (
          <Fragment key={kind}>
            <p>{kind}</p>
            {scales.map(rowOf)}
          </Fragment>
        ))}
        {found.every(({ scales }) => scales.length === 0) && words.length > 0 && <p>No scale is called that. A colour finds some, such as blue.</p>}
      </div>
      {save.error && <Problems error={save.error} />}
    </>
  )
}
