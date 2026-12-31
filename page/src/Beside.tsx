/** Drafts: a change beside the project, from the first file to the pull request, and the agent that may work in one. */
import { useState } from 'react'

import { useAsk, useChanges, useCommit, useDraftHere, useDrafts, useDropDraft, usePropose, useSolve, useStartDraft, useStop, type Beside, type Task } from './api'
import { took, when } from './format'
import { Dialog, Menu, Problems, Words } from './parts'
import { DRAFT, HOME, link, TOP } from './place'
import { asking, useWorkspace } from './workspace'

const counted = (count: number, what: string) => `${count} ${what}${count === 1 ? '' : 's'}`
/** The same page over a draft, or over the project, with what is on screen as it is. */
const over = (name: string | null, at = window.location.hash) => `${HOME}${name ? `drafts/${encodeURIComponent(name)}/` : ''}${at}`

/** What this page is over, and the way to the project, to its drafts and to a new one. */
export function Switcher() {
  const { project } = useWorkspace()
  const { data, error } = useDrafts()
  const { data: here } = useDraftHere()
  const [starting, setStarting] = useState(false)
  return (
    <>
      <Menu
        className="over"
        name="The project and its drafts"
        button={
          <>
            <strong>{project.name}</strong>
            {DRAFT && <span className="draft-name">{DRAFT}</span>}
            {here?.busy && <span className="busy" role="img" aria-label="An agent is at work" />} ▾
          </>
        }
      >
        {(close) => (
          <>
            <a href={over(null)} aria-current={DRAFT ? undefined : 'page'}>
              {project.name} <small>the project{data?.base && `, on ${data.base}`}</small>
            </a>
            {data && data.drafts.length > 0 && <p>Drafts</p>}
            {data?.drafts.map((one) => (
              <a key={one.name} href={over(one.name)} aria-current={DRAFT === one.name ? 'page' : undefined}>
                {one.name} <small>{one.busy ? 'an agent is at work' : one.about || counted(one.commits.length, 'commit')}</small>
              </a>
            ))}
            {error && <Problems error={error} />}
            <button disabled={data?.git === false} onClick={() => (close(), setStarting(true))}>
              New draft… <small>{data?.git === false ? 'needs git, which is not installed here' : 'change something beside the project'}</small>
            </button>
            {data?.others && (
              <a href={`${TOP}projects/`}>
                Other projects… <small>open one, or make a new one</small>
              </a>
            )}
          </>
        )}
      </Menu>
      {starting && <NewDraft close={() => setStarting(false)} />}
    </>
  )
}

function NewDraft({ close }: { close: () => void }) {
  const { data } = useDrafts()
  const [name, setName] = useState('')
  const [about, setAbout] = useState('')
  const [along, setAlong] = useState(true)
  const [task, setTask] = useState('')
  const start = useStartDraft()
  const files = data?.files ?? []
  const submit = async () => {
    const made = await start.mutateAsync({ name, about, along: along && files.length > 0, task })
    window.location.href = over(made.name, link('review'))
  }
  return (
    <Dialog title="New draft" close={close}>
      <p className="note">
        A copy of the project as it was at the last commit{data?.base && ` of ${data.base}`}, on a branch of its own. What you change there leaves the project as it is, until somebody accepts it as a pull request.
      </p>
      <form className="fields" onSubmit={(event) => (event.preventDefault(), void submit().catch(() => undefined))}>
        <label>
          <span>Name</span>
          <input autoFocus value={name} onChange={(event) => setName(event.target.value.replace(/[^\p{L}\p{N}_-]+/gu, '-'))} placeholder="cheaper-solar" />
        </label>
        <label>
          <span>What it is for</span>
          <input value={about} onChange={(event) => setAbout(event.target.value)} />
        </label>
        {files.length > 0 && (
          <label className="check">
            <input type="checkbox" checked={along} onChange={(event) => setAlong(event.target.checked)} />
            <span>
              Take along the {counted(files.length, 'file')} that changed since then <small>The project keeps the change too.</small>
            </span>
          </label>
        )}
        {data?.agent && (
          <label>
            <span>What an agent should do in it, if anything</span>
            <textarea rows={3} value={task} onChange={(event) => setTask(event.target.value)} />
          </label>
        )}
        {start.error && <Problems error={start.error} />}
        <div className="act">
          <button className="btn go" disabled={name === '' || start.isPending}>
            {start.isPending ? 'Starting…' : 'Start the draft'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

/** How the draft stands, on top of its review: what was done, what is left, the agent, and the way out. The project has none. */
export function Panel() {
  const { data, error } = useDraftHere()
  const { data: home } = useDrafts()
  const [open, setOpen] = useState<'propose' | 'drop' | null>(null)
  const commit = useCommit()
  if (error) return <Problems error={error} />
  if (!data) return null
  const { name, path, about, base, commits, files, pull, unsent, busy } = data
  const more = unsent + files.length > 0
  return (
    <>
      <section className="panel" aria-label="This draft">
        <div className="head">
          <div>
            <h2>{name}</h2>
            <p className="note">
              {about && `${about.replace(/[.!?]?$/, (end) => end || '.')} `}A draft of {base}, in <code>{path}</code>
            </p>
          </div>
          <div className="act">
            <button className="btn" onClick={() => setOpen('drop')}>
              Discard…
            </button>
            {pull && (
              <a className={more ? 'btn' : 'btn go'} href={pull} target="_blank" rel="noopener noreferrer">
                Pull request
              </a>
            )}
            {(!pull || more) && (
              <button className="btn go" disabled={busy || commits.length + files.length === 0} onClick={() => setOpen('propose')}>
                {pull ? 'Push what is new…' : 'Propose…'}
              </button>
            )}
          </div>
        </div>
        {files.length > 0 && !busy && (
          <div className="notice">
            <span className="grow" title={files.join('\n')}>
              <b>{files.length > 2 ? counted(files.length, 'file') : files.join(', ')}</b> {files.length === 1 ? 'is' : 'are'} changed and not committed.
            </span>
            <button className="btn" disabled={commit.isPending} onClick={() => commit.mutate(`Change ${files.length > 2 ? counted(files.length, 'file') : files.join(' and ')}`)}>
              Commit
            </button>
            {commit.error && <Problems error={commit.error} />}
          </div>
        )}
        {home?.agent && <Agent key={data.tasks.length} of={data} />}
        {!home?.agent && commits.length + files.length === 0 && <p className="note">Change a board or the model in this page, or any file in its folder, by hand or with an agent of yours.</p>}
        {commits.length > 0 && <History of={data} />}
      </section>
      {open === 'propose' && <Propose of={data} close={() => setOpen(null)} />}
      {open === 'drop' && <Drop of={data} close={() => setOpen(null)} />}
    </>
  )
}

function History({ of: { commits } }: { of: Beside }) {
  return (
    <details className="file">
      <summary>{counted(commits.length, 'commit')}</summary>
      <ol className="history">
        {commits.map(({ commit, by, at, message }) => {
          const [first, ...rest] = message.split('\n')
          const more = rest.join('\n').trim()
          return (
            <li key={commit}>
              {first}{' '}
              <small>
                {by}, {when(at)}, <code>{commit}</code>
              </small>
              {more && <Words markdown={more} />}
            </li>
          )
        })}
      </ol>
    </details>
  )
}

const STATES: Record<Task['state'], string> = { running: 'At work', done: 'Done', failed: 'Failed', stopped: 'Stopped' }

/** The agent in this draft: what it was asked last, what it says, and what it should do next. */
function Agent({ of: { tasks, busy } }: { of: Beside }) {
  const ask = useAsk()
  const stop = useStop()
  const [text, setText] = useState('')
  const last = tasks.at(-1)
  return (
    <section className="agent" aria-label="Agent">
      {last && (
        <>
          <p className="asked">{last.asked}</p>
          <p className="note" role="status">
            {busy && <span className="busy" aria-hidden="true" />} {STATES[last.state]}
            {busy ? ' for' : ' after'} {took(last.started, last.ended)}
            {busy && (
              <button className="plain" disabled={stop.isPending} onClick={() => stop.mutate(undefined)}>
                Stop
              </button>
            )}
          </p>
          {last.said.trim() && (busy ? <pre className="saying">{last.said.trim().split('\n').slice(-12).join('\n')}</pre> : <Words markdown={last.said} />)}
        </>
      )}
      {!busy && (
        <form onSubmit={(event) => (event.preventDefault(), ask.mutate(text))}>
          <textarea rows={2} aria-label="What the agent should do" placeholder={last ? 'What next?' : 'What should an agent change here? It works in this draft alone, and what it does is a commit.'} value={text} onChange={(event) => setText(event.target.value)} />
          <button className="btn" disabled={text.trim() === '' || ask.isPending}>
            Ask the agent
          </button>
        </form>
      )}
      {ask.error && <Problems error={ask.error} />}
    </section>
  )
}

function Propose({ of, close }: { of: Beside; close: () => void }) {
  const { known } = useWorkspace()
  const { data: changes } = useChanges('main')
  const [title, setTitle] = useState(of.about || of.commits.at(-1)?.message.split('\n')[0] || '')
  const [text, setText] = useState('')
  const propose = usePropose()
  const solve = useSolve()
  const open = known.filter((one) => changes?.cases.some(({ case: name, now }) => name === one.name && now && 'run' in now && now.run === null))
  const { data } = propose
  if (data)
    return (
      <Dialog title={data.pull ? 'It is proposed' : 'The branch is pushed'} close={close}>
        {data.pull ? (
          <p>
            <a className="plain" href={data.pull} target="_blank" rel="noopener noreferrer">
              {data.pull}
            </a>
          </p>
        ) : (
          <>
            <Problems error={data.problem ?? ''} />
            <p>
              Open the pull request by hand{data.link ? ': ' : `, from ${of.branch} into ${of.base}.`}
              {data.link && (
                <a className="plain" href={data.link} target="_blank" rel="noopener noreferrer">
                  {data.link}
                </a>
              )}
            </p>
          </>
        )}
      </Dialog>
    )
  return (
    <Dialog title={of.pull ? 'Push what is new' : `Propose ${of.name}`} close={close}>
      <p className="note">
        {of.pull
          ? `This pushes ${of.branch} to origin, and the pull request has it then.`
          : `This pushes ${of.branch} to origin and opens a pull request into ${of.base}. Below your text it says what the change does to the results.`}
      </p>
      {open.length > 0 && (
        <div className="notice">
          <span className="grow">
            <b>{open.length > 3 ? counted(open.length, 'case') : open.map((one) => one.name).join(', ')}</b> {open.length === 1 ? 'has' : 'have'} no answer yet, so nothing says what the change does there.
          </span>
          <button className="btn" onClick={() => (solve.mutate(asking(open)), close())}>
            Solve first
          </button>
        </div>
      )}
      <form className="fields" onSubmit={(event) => (event.preventDefault(), propose.mutate({ title, text }))}>
        <label>
          <span>{of.pull ? 'What is new' : 'Title'}</span>
          <input autoFocus value={title} onChange={(event) => setTitle(event.target.value)} />
        </label>
        {!of.pull && (
          <label>
            <span>Why</span>
            <textarea rows={4} value={text} onChange={(event) => setText(event.target.value)} />
          </label>
        )}
        {propose.error && <Problems error={propose.error} />}
        <div className="act">
          <button className="btn go" disabled={title.trim() === '' || propose.isPending}>
            {propose.isPending ? 'Pushing…' : of.pull ? 'Push' : 'Open the pull request'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

function Drop({ of, close }: { of: Beside; close: () => void }) {
  const drop = useDropDraft()
  const lost = [of.unsent > 0 && counted(of.unsent, 'commit'), of.files.length > 0 && counted(of.files.length, 'changed file')].filter(Boolean).join(' and ')
  return (
    <Dialog title={`Discard ${of.name}`} close={close}>
      <p>{lost ? `Nothing else has its ${lost}. What is discarded is gone for good.` : 'All it has is on origin or in the project, and stays there.'}</p>
      {drop.error && <Problems error={drop.error} />}
      <div className="act">
        <button className="btn go" disabled={drop.isPending} onClick={() => drop.mutate(undefined, { onSuccess: () => window.location.replace(over(null, link('boards'))) })}>
          {lost ? 'Discard it all the same' : 'Discard it'}
        </button>
      </div>
    </Dialog>
  )
}
