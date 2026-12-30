import { lazy, Suspense } from 'react'

import { useCheck, useModel, useSaveText, useText, type Text } from './api'
import { useDraft } from './drafts'
import { Kept, Problems, Segment } from './parts'
import { go, link, said } from './place'
import { useWorkspace } from './workspace'

const Math = lazy(() => import('./Math'))
const Editor = lazy(() => import('./Editor'))
const AS = [['math', 'Maths'], ['yaml', 'YAML'], ['edit', 'Edit']] as const
const FILE = 'model.yaml'

/** The spec: as maths and as YAML for one case, and the file that every scenario starts from, to be changed. */
export function Model() {
  const { place, project, cases, known } = useWorkspace()
  const names = known.filter((one) => one.filed || one.run?.given).map((one) => one.name)
  const scenario = place.asked.get('scenario') || cases.find((name) => names.includes(name)) || names[0]
  const ways = Object.keys(project.scenarios).length > 0 ? AS : AS.filter(([one]) => one !== 'edit')
  const as = ways.find(([one]) => one === place.asked.get('as'))?.[0] ?? 'math'
  const solved = scenario && project.scenarios[scenario] ? 'The spec as this scenario solves it, with its patches laid over model.yaml.' : 'The spec that this archive was solved with.'
  return (
    <>
      <div className="head">
        <div>
          <h1>Model</h1>
          <p className="lede">
            {as === 'edit' ? 'The file that every scenario starts from. The patches of a scenario are laid over it.' : solved}
          </p>
        </div>
        <div className="act">
          {as !== 'edit' && (
            <select aria-label="Scenario" value={scenario} onChange={(event) => go(link('model', '', said(place.asked, 'scenario', [event.target.value])))}>
              {names.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          )}
          <Segment of={ways} on={as} pick={(one) => go(link('model', '', said(place.asked, 'as', [one])))} name="Show the model as" />
        </div>
      </div>
      {as === 'edit' ? <File /> : scenario && <Solved scenario={scenario} as={as} />}
    </>
  )
}

function Solved({ scenario, as }: { scenario: string; as: 'math' | 'yaml' }) {
  const { data, error } = useModel(scenario)
  if (error) return <Problems error={error} />
  if (!data) return <p className="note">Reading the model…</p>
  return <Suspense fallback={<p className="note">Typesetting…</p>}>{as === 'math' ? <Math markdown={data.markdown} /> : <Editor value={data.yaml} onChange={() => {}} readOnly />}</Suspense>
}

/** `model.yaml` in an editor. The server has it loaded before it is written, and what is refused is marked on its line. */
function File() {
  const { data, error } = useText()
  const { data: found = [] } = useCheck()
  const [draft, change] = useDraft<Text>(FILE)
  const save = useSaveText()
  if (error) return <Problems error={error} />
  if (!data) return <p className="note">Reading the model…</p>
  const now = draft ?? data
  const type = (text: string) => {
    if (save.isError) save.reset()
    change(text === data.text ? null : { digest: now.digest, text })
  }
  const keep = () => save.mutate(now, { onSuccess: () => change(null) })
  const keys = (event: React.KeyboardEvent) => {
    if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 's') return
    event.preventDefault()
    if (draft && !save.isPending) keep()
  }
  const refused = draft ? save.error?.message : found.find(({ problem }) => problem.startsWith(`${FILE}: `))?.problem
  return (
    <div onKeyDown={keys}>
      {draft && <Kept file={FILE} fits={draft.digest === data.digest} save={save} keep={keep} discard={() => change(null)} />}
      <Suspense fallback={<p className="note">Opening the editor…</p>}>
        <Editor value={now.text} onChange={type} readOnly={save.isPending} refused={refused?.replace(`${FILE}: `, '') ?? null} />
      </Suspense>
    </div>
  )
}
