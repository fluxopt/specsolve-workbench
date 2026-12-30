/** Drafts: a change beside the project, from the first file to the pull request, and the agent that may work in one. */
import { useState } from 'react'

import { useAsk, useChanges, useCommit, useDraftHere, useDrafts, useDropDraft, usePropose, useSolve, useStartDraft, useHomeless, moveIn, useStop, useUpdate, type Beside, type Besides, type Task } from './api'
import { took, when } from './format'
import { Dialog, Diff, Menu, Problems, Words } from './parts'
import { DRAFT, HOME, link } from './place'
import { useWorkspace } from './workspace'

const counted = (count: number, what: string) => `${count} ${what}${count === 1 ? '' : 's'}`
/** The same page over a draft, or over the project, with what is on screen as it is. */
const over = (name: string | null, at = window.location.hash) => `${HOME}${name ? `drafts/${encodeURIComponent(name)}/` : ''}${at}`

/** What this page is over, and the way to the project, to its drafts and to a new one. */
export function Switcher() {
  const { project } = useWorkspace()
  const { data, error } = useDrafts()
  const { data: here } = useDraftHere()
  const [starting, setStarting] = useState(false)
  const waits = useHomeless()
  const mine = data?.drafts.filter((one) => !project.person || one.by === project.person) ?? []
  const others = data?.drafts.filter((one) => !mine.includes(one)) ?? []
  const listed = (title: string, some: Besides['drafts']) =>
    some.length > 0 && (
      <>
        <p>{title}</p>
        {some.map((one) => (
          <a key={one.name} href={over(one.name)} aria-current={DRAFT === one.name ? 'page' : undefined}>
            {one.name} <small>{[one.busy ? 'an agent is at work' : one.about, one.by !== project.person && one.by].filter(Boolean).join(', ')}</small>
          </a>
        ))}
      </>
    )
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
            {listed(project.person ? 'Your drafts' : 'Drafts', mine)}
            {listed('Drafts of others', others)}
            {error && <Problems error={error} />}
            <button onClick={() => (close(), setStarting(true))}>
              New draft… <small>change something beside the project</small>
            </button>
          </>
        )}
      </Menu>
      {starting && <NewDraft close={() => setStarting(false)} then={({ name }) => window.location.assign(over(name, link('review')))} />}
      {waits && <NewDraft waits close={() => waits.drop(new Error('It is not saved, because here only a draft changes the project.'))} then={(made) => moveIn(made, waits)} />}
    </>
  )
}

/** Who is signed in, on the server of a team, and the way out, which is a page of the proxy that they signed in at. */
export function Person() {
  const { project: { person } } = useWorkspace()
  if (!person) return null
  return (
    <Menu button={`${person} ▾`} className="person" name={`Signed in as ${person}`}>
      {() => <a href="/oauth2/sign_out">Sign out</a>}
    </Menu>
  )
}

/** The name of a new draft and what it is for, and *then* the way into what is made. A change *waits* for it, or nothing does. */
function NewDraft({ close, then, waits = false }: { close: () => void; then: (made: Beside) => void; waits?: boolean }) {
  const { data } = useDrafts()
  const [name, setName] = useState('')
  const [about, setAbout] = useState('')
  const [along, setAlong] = useState(true)
  const [task, setTask] = useState('')
  const start = useStartDraft()
  const files = data?.files ?? []
  const submit = async () => {
    const made = await start.mutateAsync({ name, about, along: along && files.length > 0, task })
    then(made)
  }
  return (
    <Dialog title={waits ? 'Save in a draft' : 'New draft'} close={close}>
      <p className="note">
        {waits
          ? 'Everybody here works on this project, so a change goes into a draft of it. The project has it once somebody accepts the draft as a pull request.'
          : `A copy of the project as it was at the last commit${data?.base ? ` of ${data.base}` : ''}, on a branch of its own. What you change there leaves the project as it is, until somebody accepts it as a pull request.`}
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
        {data?.agent && !waits && (
          <label>
            <span>What an agent should do in it, if anything</span>
            <textarea rows={3} value={task} onChange={(event) => setTask(event.target.value)} />
          </label>
        )}
        {start.error && <Problems error={start.error} />}
        <div className="act">
          <button className="btn go" disabled={name === '' || start.isPending}>
            {start.isPending ? 'Starting…' : waits ? 'Start it and save' : 'Start the draft'}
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
  const { project: { person } } = useWorkspace()
  const [open, setOpen] = useState<'propose' | 'drop' | null>(null)
  const commit = useCommit()
  if (error) return <Problems error={error} />
  if (!data) return null
  const { name, path, about, by, base, landed, commits, files, pull, unsent, busy } = data
  const isTheirs = person !== null && by !== null && by !== person
  const more = unsent + files.length > 0
  return (
    <>
      <section className="panel" aria-label="This draft">
        <div className="head">
          <div>
            <h2>{name}</h2>
            <p className="note">
              {about && `${about.replace(/[.!?]?$/, (end) => end || '.')} `}A draft of {base},{' '}
              {person ? `started by ${by === person ? 'you' : (by ?? 'somebody at the server')}` : (
                <>
                  in <code>{path}</code>
                </>
              )}
            </p>
          </div>
          <div className="act">
            <button className="btn" disabled={isTheirs} title={isTheirs ? `${by} started it, and alone can discard it` : undefined} onClick={() => setOpen('drop')}>
              Discard…
            </button>
            {pull && (
              <a className={more ? 'btn' : 'btn go'} href={pull} target="_blank" rel="noopener noreferrer">
                Pull request
              </a>
            )}
            {(!pull || more) && !landed && (
              <button className="btn go" disabled={busy || commits.length + files.length === 0} onClick={() => setOpen('propose')}>
                {pull ? 'Push what is new…' : 'Propose…'}
              </button>
            )}
          </div>
        </div>
        {landed ? (
          <p className="notice">
            <span className="grow">
              <b>{base} has all of it.</b> Nothing is lost with this draft any more.
            </span>
          </p>
        ) : (
          <Behind of={data} />
        )}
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

/** That the project has moved on, and the way to take that in. Where both have changed the same lines, somebody says whose stay. */
function Behind({ of: { base, behind, busy, files } }: { of: Beside }) {
  const update = useUpdate()
  const both = Object.entries(update.data?.both ?? {})
  if (behind === 0) return null
  return (
    <div className="notice">
      <span className="grow">
        <b>
          {base} has got {counted(behind, 'commit')}
        </b>{' '}
        since this draft was started or last brought up to date.
        {both.length > 0 && ` Both have changed the same lines, which are below. What else they have changed is joined. Whose lines should stay?`}
      </span>
      {both.length > 0 ? (
        <>
          <button className="btn" disabled={update.isPending} onClick={() => update.mutate('draft')}>
            Those of this draft (+)
          </button>
          <button className="btn" disabled={update.isPending} onClick={() => update.mutate('base')}>
            Those of {base} (−)
          </button>
        </>
      ) : (
        <button className="btn" disabled={busy || files.length > 0 || update.isPending} title={files.length > 0 ? 'Commit what has changed first' : undefined} onClick={() => update.mutate(null)}>
          {update.isPending ? 'Joining…' : 'Bring it up to date'}
        </button>
      )}
      {both.map(([path, lines]) => (
        <div key={path} className="clash">
          <code>{path}</code>
          {lines.length > 0 && <Diff lines={lines} />}
        </div>
      ))}
      {update.error && <Problems error={update.error} />}
    </div>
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
  const { data: changes } = useChanges('main')
  const [title, setTitle] = useState(of.about || of.commits.at(-1)?.message.split('\n')[0] || '')
  const [text, setText] = useState('')
  const propose = usePropose()
  const solve = useSolve()
  const open = changes?.scenarios.filter(({ now }) => now && 'run' in now && !now.solved).map(({ scenario }) => scenario) ?? []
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
            <b>{open.length > 3 ? counted(open.length, 'case') : open.join(', ')}</b> {open.length === 1 ? 'has' : 'have'} no answer yet, so nothing says what the change does there.
          </span>
          <button className="btn" onClick={() => (solve.mutate(open.map((scenario) => ({ scenario, levers: {} }))), close())}>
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
