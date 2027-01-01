import { lazy, Suspense } from 'react'

import { useCheck, useFiles, useModel, useSaveText, useText, type Text } from './api'
import { useEdit } from './edits'
import { Loading, Segment, Unsaved } from './parts'
import { go, link, withParam } from './place'
import { useWorkspace } from './workspace'

const Math = lazy(() => import('./Math'))
const Editor = lazy(() => import('./Editor'))
const AS = [['math', 'Math'], ['yaml', 'YAML'], ['files', 'Files']] as const
const SPEC = 'spec.yaml'

/** The model as math and as YAML, or that of an archive, and the files that it is made of, to be changed. */
export function Model() {
  const { place, project, allCases } = useWorkspace()
  const archives = [...new Map(allCases.filter((one) => one.imported && one.run).map((one) => [one.run!.split('/')[0]!, one.name]))]
  const models = [...(project.solves ? [['', SPEC]] : []), ...archives.map(([folder, name]) => [name, folder])] as [string, string][]
  const ways = project.solves ? AS : AS.filter(([one]) => one !== 'files')
  const as = ways.find(([one]) => one === place.params.get('as'))?.[0] ?? 'math'
  const [of] = models.find(([name]) => name === place.params.get('of')) ?? models[0] ?? ['']
  const pick = (key: string, one: string) => go(link('model', '', withParam(place.params, key, [one])))
  return (
    <>
      <div className="head">
        <div>
          <h1>Model</h1>
          <p className="lede">
            {as === 'files' ? 'The files that every solve starts from. What you save here is what is solved next.' : of ? 'The spec that this archive was solved with.' : 'The spec as it is solved next.'}
          </p>
        </div>
        <div className="act">
          {as !== 'files' && models.length > 1 && (
            <select aria-label="Whose model" value={of} onChange={(event) => pick('of', event.target.value)}>
              {models.map(([name, words]) => (
                <option key={name} value={name}>
                  {words}
                </option>
              ))}
            </select>
          )}
          <Segment of={ways} on={as} pick={(one) => pick('as', one)} name="Show the model as" />
        </div>
      </div>
      {as === 'files' ? <Files on={place.params.get('file')} pick={(one) => pick('file', one)} /> : models.length > 0 ? <Solved of={of} as={as} /> : <p className="note">No archive is read yet.</p>}
    </>
  )
}

function Solved({ of, as }: { of: string; as: 'math' | 'yaml' }) {
  const { data, error } = useModel(of)
  if (error || !data) return <Loading error={error}>Reading the model…</Loading>
  return <Suspense fallback={<p className="note">Typesetting…</p>}>{as === 'math' ? <Math markdown={data.markdown} /> : <Editor value={data.yaml} onChange={() => {}} readOnly />}</Suspense>
}

function Files({ on, pick }: { on: string | null; pick: (file: string) => void }) {
  const { data: files, error } = useFiles()
  if (error || !files) return <Loading error={error}>Reading the files…</Loading>
  const file = files.find((one) => one === on) ?? SPEC
  return (
    <>
      <div className="act">
        <select aria-label="File" value={file} onChange={(event) => pick(event.target.value)}>
          {files.map((one) => (
            <option key={one}>{one}</option>
          ))}
        </select>
      </div>
      <File key={file} name={file} />
    </>
  )
}

/** A file in an editor. The server reads it as what it is before it is written, and what is refused in the model is marked on its line. */
function File({ name }: { name: string }) {
  const { data, error } = useText(name)
  const { data: problems = [] } = useCheck()
  const [edit, change] = useEdit<Text>(name)
  const save = useSaveText(name)
  if (error || !data) return <Loading error={error}>Reading {name}…</Loading>
  const now = edit ?? data
  const type = (text: string) => {
    if (save.isError) save.reset()
    change(text === data.text ? null : { digest: now.digest, text })
  }
  const keep = () => save.mutate(now, { onSuccess: () => change(null) })
  const keys = (event: React.KeyboardEvent) => {
    if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 's') return
    event.preventDefault()
    if (edit && !save.isPending) keep()
  }
  const refused = edit ? save.error?.message : problems.find((problem) => problem.startsWith(`${name}: `))
  return (
    <div onKeyDown={keys}>
      {edit && <Unsaved file={name} fits={edit.digest === data.digest} save={save} keep={keep} discard={() => change(null)} />}
      {name === SPEC ? (
        <Suspense fallback={<p className="note">Opening the editor…</p>}>
          <Editor value={now.text} onChange={type} readOnly={save.isPending} refused={refused?.replace(`${name}: `, '') ?? null} />
        </Suspense>
      ) : (
        <textarea className="file-text" aria-label={name} spellCheck={false} wrap="off" value={now.text} readOnly={save.isPending} onChange={(event) => type(event.target.value)} />
      )}
    </div>
  )
}
