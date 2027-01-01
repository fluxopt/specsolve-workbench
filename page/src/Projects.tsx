/** The projects of this machine: open one that was opened before, any other folder that has one, or make a new one. */
import { useState, type ReactNode } from 'react'

import { useForget, useOpen, useProjects, type KnownProject } from './api'
import { desktop } from './desktop'
import { Loading, Problems } from './parts'
import { TOP } from './place'

const open = ({ at }: KnownProject) => (window.location.href = `${TOP}${at}`)

export function Projects() {
  const { data, error } = useProjects()
  const forget = useForget()
  if (error || !data) return <main className="alone"><Loading error={error}>Reading the projects…</Loading></main> // prettier-ignore
  return (
    <main className="alone start">
      <h1>Projects</h1>
      {data.projects.length > 0 ? (
        <ul className="projects" aria-label="Opened before">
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

interface Form {
  title: string
  about: string
  /** The project that the form asks for, or `null` while something is missing. */
  project: { path: string; example: string | null } | null
  /** The button, and what it says meanwhile. */
  words: [string, string]
  children: ReactNode
}
/** A way to a project, which is opened once it is there. */
function ProjectForm({ title, about, project, words, children }: Form) {
  const ask = useOpen()
  return (
    <section className="panel" aria-label={title}>
      <h2>{title}</h2>
      <p className="note">{about}</p>
      <form className="fields" onSubmit={(event) => (event.preventDefault(), project && ask.mutate(project, { onSuccess: open }))}>
        {children}
        {ask.error && <Problems error={ask.error} />}
        <div className="act">
          <button className="btn go" disabled={project === null || ask.isPending}>
            {words[ask.isPending ? 1 : 0]}
          </button>
        </div>
      </form>
    </section>
  )
}

function New({ examples, within }: { examples: Record<string, string>; within: string }) {
  const [name, setName] = useState('')
  const [folder, setFolder] = useState(within)
  const [example, setExample] = useState(Object.keys(examples)[0]!)
  // The server says how the folders of its machine are written.
  const path = `${folder.replace(/[\\/]+$/, '')}${within.includes('\\') ? '\\' : '/'}${name.trim()}`
  return (
    <ProjectForm title="New project" about="It starts as a copy of an example, which you then change." project={name.trim() && folder.trim() ? { path, example } : null} words={['Make the project', 'Making it…']}>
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
    </ProjectForm>
  )
}

function Open() {
  const [folder, setFolder] = useState('')
  return (
    <ProjectForm
      title="Open a folder"
      about="One that has a spec.yaml, or the archives of specsolve in runs/. To open a project is to run it, as its data may be made by Python. So open only what you trust."
      project={folder.trim() ? { path: folder, example: null } : null}
      words={['Open', 'Opening…']}
    >
      <Folder label="Folder" title="Open a project" folder={folder} setFolder={setFolder} />
    </ProjectForm>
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
