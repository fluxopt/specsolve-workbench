/** The colour of a label in a legend, and the panel in which it gets another one on every chart. */
import { use, type ReactNode } from 'react'

import { HUES, useRecolor, type Cell } from './api'
import { paint, ProjectContext } from './chart'
import { Menu, Problems } from './parts'

interface Recoloring {
  /** What it is the colour of, as `colors.yaml` has it and as the chart prints it. */
  label: string
  words: string
  /** The column of `colors.yaml` that it is in, and the one of the chart. */
  column: string
  chart: string
  /** The colour of each label of the chart. One that is not there is grey. */
  colors: [Cell, string][]
  children: ReactNode
}

export function Recolor({ label, words, column, chart, colors, children }: Recoloring) {
  const { colored } = use(ProjectContext)
  const save = useRecolor()
  const shown = Object.fromEntries(colors.map(([one, hue]) => [String(one), hue]))
  const other = (hue: string) => Object.keys(shown).find((one) => one !== label && shown[one] === hue)
  return (
    <Menu button={children} className="hue" name={`Colour of ${words}`} title={`Change the colour of ${words}`}>
      {(close) => {
        const give = (color: string | null) => save.mutate({ column, label, color, chart, shown }, { onSuccess: close })
        return (
          <>
            <p>{words}, on every chart</p>
            <div className="hues" role="group" aria-label={`Colours for ${words}`}>
              {HUES.map((hue) => (
                <button
                  key={hue}
                  aria-label={hue}
                  aria-pressed={shown[label] === hue}
                  title={other(hue) ? `${hue}, and ${other(hue)} gets ${shown[label] ?? 'grey'}` : hue}
                  disabled={save.isPending}
                  style={{ background: paint(hue) }}
                  onClick={() => give(hue)}
                />
              ))}
            </div>
            {colored.includes(column) && (
              <button disabled={save.isPending} onClick={() => give(null)}>
                Automatic
                <small>for all of {column}</small>
              </button>
            )}
            {save.error && <Problems error={save.error} />}
          </>
        )
      }}
    </Menu>
  )
}
