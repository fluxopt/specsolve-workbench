/** What a chart is outside of the page, as the items of a menu: its numbers, a picture, and a script that draws it. */
import type { Cell, DrawnTile, Filter, Labels } from './api'
import { withUnit } from './format'
import { withLines } from './lines'
import { fileName, saveNumbers, savePicture, saveScript } from './save'
import { hasScript, scriptOf } from './script'
import { useWorkspace } from './workspace'

interface Exported {
  /** What the files are called. */
  title: string
  shown: DrawnTile
  labels: Labels
  /** What the dashboard keeps of it. */
  filters?: Filter[]
  /** What is on screen, to take a picture of. */
  drawn: () => HTMLElement
  close: () => void
  fail: (error: unknown) => void
}

export function Exports({ title, shown, labels, filters = [], drawn, close, fail }: Exported) {
  const { project, allCases } = useWorkspace()
  const save = (does: () => void | Promise<void>) => {
    close()
    fail(null)
    void Promise.resolve().then(does).catch(fail)
  }
  const script = () => {
    if (!('rows' in shown)) return
    const tile = withUnit(shown)
    const named = (one: Cell | Cell[] | undefined) => (one === undefined ? [] : [one].flat().map(String))
    const kept = filters.filter(({ column, pick, chosen, options }) => (pick === 'one' || chosen.length < options.length) && (column in shown.columns || (shown.show !== null && column === project.compared)))
    const compared = project.compared in shown.columns ? shown.rows.map((row) => String(row[project.compared])) : [...named(shown.at[project.compared]), ...kept.flatMap(({ column, chosen }) => (column === project.compared ? chosen.map(String) : []))]
    const runs = allCases.filter(({ name, run }) => run !== null && (compared.includes(name) || name === shown.against)).map(({ name, run }) => `${name} (run ${run!.split('/')[0]})`)
    const about = [
      ...(shown.description ? [shown.description, ''] : []),
      `Project: ${project.name}`,
      `Shown: ${shown.show ?? `the view ${shown.view}`}${shown.against ? `, as the change from ${shown.against}` : ''}`,
      ...(shown.aggregation ? [`Aggregation: ${shown.aggregation}`] : []),
      ...kept.map(({ column, chosen }) => `Kept of ${column}: ${chosen.join(', ')}`),
      ...(runs.length > 0 ? [`Cases: ${runs.join(', ')}`] : []),
      ...(shown.notes ?? []).map((one) => `Note: ${one}`),
    ]
    saveScript(title, scriptOf({ tile, table: shown, labels, compared: project.compared, file: fileName(title, 'py'), about }))
  }
  return (
    <>
      {'rows' in shown && <button onClick={() => save(() => saveNumbers(title, withLines(shown)))}>Numbers as CSV</button>}
      <button onClick={() => save(() => savePicture(title, drawn()))}>Picture as PNG</button>
      {'rows' in shown && shown.mark !== 'table' && (
        <button disabled={!hasScript(shown)} title={hasScript(shown) ? 'A script with the numbers in it, which uv run draws as a PDF, an SVG and a PNG' : 'Only a chart with axes has a script'} onClick={() => save(script)}>
          Figure as Python
        </button>
      )}
    </>
  )
}
