/** The projects of this machine: open one that was opened before, any other folder that has one, or make a new one. */
import { useState } from 'react'

import { useForget, useOpen, useProjects, type Known } from './api'
import { desktop } from './desktop'
import { Problems } from './parts'
import { TOP } from './place'

const open = ({ at }: Known) => (window.location.href = `${TOP}${at}`)

export function Projects() {
  const { data, error } = useProjects()
  const forget = useForget()
  if (error) return <main className="alone"><Problems error={error} /></main> // prettier-ignore
  if (!data) return <main className="alone note">Reading the projects…</main>
  return (
    <main className="alone start">
      <h1>Projects</h1>
      {data.projects.length > 0 ? (
        <ul className="known" aria-label="Opened before">
          {data.projects.map((one) => (
            <li key={one.key}>
              <a href={`${TOP}${one.at}`}>
                <strong>{one.name}</strong> <small>{one.path}</small>
              </a>
              <button className="plain" aria-label={`Take ${one.name} off this list`} title="Take it off this list. The folder stays." onClick={() => forget.mutate(one.key)}>
                ✕
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="lede">A project is a folder with a model, its data and its charts. None was opened on this computer yet, so start with a new one.</p>
      )}
      {forget.error && <Problems error={forget.error} />}
      <div className="two">
        <New examples={data.examples} within={data.folder} />
        <Open />
      </div>
    </main>
  )
}

function New({ examples, within }: { examples: Record<string, string>; within: string }) {
  const [name, setName] = useState('')
  const [folder, setFolder] = useState(within)
  const [example, setExample] = useState(Object.keys(examples)[0]!)
  const make = useOpen()
  // The server says how the folders of its machine are written.
  const path = `${folder.replace(/[\\/]+$/, '')}${within.includes('\\') ? '\\' : '/'}${name.trim()}`
  return (
    <section className="panel" aria-label="New project">
      <h2>New project</h2>
      <p className="note">It starts as a copy of an example, which you then change.</p>
      <form className="fields" onSubmit={(event) => (event.preventDefault(), make.mutate({ path, example }, { onSuccess: open }))}>
        <label>
          <span>Name</span>
          <input value={name} onChange={(event) => setName(event.target.value.replace(/[\\/:*?"<>|]/g, '-'))} placeholder="my-study" />
        </label>
        <fieldset>
          <legend>Start from</legend>
          {Object.entries(examples).map(([one, about]) => (
            <label key={one} className="check">
              <input type="radio" name="example" checked={one === example} onChange={() => setExample(one)} />
              <span>
                {one} <small>{about}</small>
              </span>
            </label>
          ))}
        </fieldset>
        <Folder label="In the folder" title="Where to make the project" folder={folder} setFolder={setFolder} />
        {make.error && <Problems error={make.error} />}
        <div className="act">
          <button className="btn go" disabled={name.trim() === '' || folder.trim() === '' || make.isPending}>
            {make.isPending ? 'Making it…' : 'Make the project'}
          </button>
        </div>
      </form>
    </section>
  )
}

function Open() {
  const [folder, setFolder] = useState('')
  const ask = useOpen()
  const submit = (path: string) => ask.mutate({ path, example: null }, { onSuccess: open })
  return (
    <section className="panel" aria-label="Open a folder">
      <h2>Open a folder</h2>
      <p className="note">One that has a spec.yaml, or the archives of specsolve in runs/. To open a project is to run it, as its data may be made by Python. So open only what you trust.</p>
      <form className="fields" onSubmit={(event) => (event.preventDefault(), submit(folder))}>
        <Folder label="Folder" title="Open a project" folder={folder} setFolder={setFolder} />
        {ask.error && <Problems error={ask.error} />}
        <div className="act">
          <button className="btn go" disabled={folder.trim() === '' || ask.isPending}>
            {ask.isPending ? 'Opening…' : 'Open'}
          </button>
        </div>
      </form>
    </section>
  )
}

/** A folder by its path, or as it is chosen in the window that the system has for it. */
function Folder({ label, title, folder, setFolder }: { label: string; title: string; folder: string; setFolder: (folder: string) => void }) {
  const choose = async () => {
    const chosen = await desktop!.folder(title)
    if (chosen !== null) setFolder(chosen)
  }
  return (
    <label>
      <span>{label}</span>
      <span className="folder">
        <input value={folder} onChange={(event) => setFolder(event.target.value)} placeholder="~/studies/north-sea" spellCheck={false} />
        {desktop && (
          <button type="button" className="btn" onClick={() => void choose()}>
            Choose…
          </button>
        )}
      </span>
    </label>
  )
}
