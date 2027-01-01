/** The small pieces every part of the page is made of. */
import { Component, lazy, Suspense, useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react'

import type { Case } from './workspace'

/** An element with its width and height, which are known before anything of it is on screen. */
export function useSize<T extends HTMLElement>() {
  const box = useRef<T>(null)
  const [size, setSize] = useState<readonly [number, number] | null>(null)
  useLayoutEffect(() => {
    const { current } = box
    if (!current) return
    const look = () => setSize((before) => (before?.[0] === current.offsetWidth && before[1] === current.offsetHeight ? before : [current.offsetWidth, current.offsetHeight]))
    look()
    const watch = new ResizeObserver(look)
    watch.observe(current)
    return () => watch.disconnect()
  }, [])
  return [box, size] as const
}

/** What went wrong, in the server's own words, one problem per line. */
export function Problems({ error }: { error: unknown }) {
  const lines = (error instanceof Error ? error.message : String(error)).split('\n')
  return (
    <div className="problems" role="alert">
      {lines.map((line, at) => (
        <div key={at}>{line}</div>
      ))}
    </div>
  )
}

/** What stands where data will be: what is being done, or the error there is instead. */
export const Loading = ({ error, children }: { error: unknown; children: ReactNode }) => (error ? <Problems error={error} /> : <p className="note">{children}</p>)

interface Keeping {
  file: string
  /** Whether the file is still the one that was changed. */
  fits: boolean
  save: { isPending: boolean; error: unknown; reset: () => void }
  keep: () => void
  discard: () => void
}
/** That something was changed and is in no file yet, and the way to save it. */
export function Unsaved({ file, fits, save, keep, discard }: Keeping) {
  if (!fits && save.isPending) return null
  return (
    <div className="notice" role="status">
      <span className="grow">
        {fits ? 'Your changes are not in ' : 'Your changes no longer fit '}
        <code>{file}</code>
        {fits ? ' yet.' : ', which has changed in the meantime.'}
      </span>
      {fits && (
        <button className="btn go" disabled={save.isPending} onClick={keep}>
          Save
        </button>
      )}
      <button className="btn" disabled={save.isPending} onClick={() => (save.reset(), discard())}>
        Discard
      </button>
      {Boolean(save.error) && <Problems error={save.error} />}
    </div>
  )
}

interface Parted {
  /** What the part is made of. Another one is a new try. */
  of: unknown
  /** What it is called, to say which one stopped. */
  what: string
  className?: string
  children: ReactNode
}
/** A part of the page that stops alone, where it cannot draw what it was given. */
export class Whole extends Component<Parted, { error: Error | null; of: unknown }> {
  override state = { error: null, of: this.props.of }
  static getDerivedStateFromError = (error: Error) => ({ error })
  static getDerivedStateFromProps = ({ of }: Parted, state: { of: unknown }) => (Object.is(of, state.of) ? null : { of, error: null })
  override render() {
    const { what, className, children } = this.props
    const error = this.state.error as Error | null
    if (!error) return <div className={className}>{children}</div>
    return (
      <div className="problems" role="alert">
        <p>
          {what} could not be drawn. The rest of the page still works. ({error.message})
        </p>
        <button className="plain" onClick={() => this.setState({ error: null })}>
          Try again
        </button>
      </div>
    )
  }
}

const TONES = { good: '✓', warning: '!', critical: '✕', quiet: '○' }
type Tone = keyof typeof TONES

/** Where a case stands, as a tone and the words for it. */
function standing({ job, state, status, answered }: Case): [Tone, string] {
  if (job?.state === 'running') return ['quiet', 'solving']
  if (job?.state === 'queued') return ['quiet', 'waiting to be solved']
  if (job?.state === 'failed') return ['critical', 'the solve failed']
  if (state === 'refused') return ['critical', 'cannot run']
  if (state === 'changed') return ['warning', 'changed since it was solved']
  if (status === null) return ['quiet', 'not solved yet']
  if (status === 'optimal') return ['good', 'solved']
  return answered ? ['warning', `${status}, with a solution`] : ['critical', status]
}

/** A state as an icon and a word, so that colour is never the only sign of it. */
export function Badge({ of }: { of: Case }) {
  const [tone, words] = standing(of)
  return (
    <span className={`badge ${tone}`}>
      <span className="icon" aria-hidden="true">
        {TONES[tone]}
      </span>
      {words}
    </span>
  )
}

/** The icon alone, for a list, where a case that is solved needs none. */
export function Mark({ of }: { of: Case }) {
  const [tone, words] = standing(of)
  if (tone === 'good') return null
  return (
    <span className={`badge ${tone}`} role="img" aria-label={words} title={words}>
      <span className={of.job?.state === 'running' ? 'icon busy' : 'icon'} aria-hidden="true">
        {TONES[tone]}
      </span>
    </span>
  )
}

const Markdown = lazy(() => import('./Math').then(({ Words }) => ({ default: Words }), () => ({ default: ({ markdown }: { markdown: string }) => <pre>{markdown}</pre> })))
/** What somebody wrote in Markdown, and as it was written until that can be drawn. */
export const Words = ({ markdown }: { markdown: string }) => (
  <Suspense fallback={<pre>{markdown}</pre>}>
    <Markdown markdown={markdown} />
  </Suspense>
)

/** Text to take into a file, with a button that copies it. */
export function Snippet({ file, text }: { file: string; text: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div>
      <div className="act">
        <code>{file}</code>
        <button className="plain" onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true))}>
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre>{text}</pre>
    </div>
  )
}

/** *some* with *one*, or without it where it is among them. */
export const toggled = (some: string[], one: string) => (some.includes(one) ? some.filter((other) => other !== one) : [...some, one])

interface Segments<T extends string> {
  of: readonly (readonly [T, string])[]
  on: T
  pick: (one: T) => void
  name: string
}
export function Segment<T extends string>({ of, on, pick, name }: Segments<T>) {
  return (
    <div className="seg" role="group" aria-label={name}>
      {of.map(([one, title]) => (
        <button key={one} type="button" aria-pressed={one === on} onClick={() => pick(one)}>
          {title}
        </button>
      ))}
    </div>
  )
}

/** One of a dimension's labels: a button each for a few, and a slider for more than fit beside each other. */
export function Pick({ name, of, on, pick }: { name: string; of: string[]; on: string; pick: (one: string, sliding: boolean) => void }) {
  const at = of.indexOf(on)
  return (
    <div className="pick">
      <span className="note">{name}</span>
      {of.length > 6 ? (
        <>
          <input type="range" aria-label={name} aria-valuetext={on} min={0} max={of.length - 1} value={at} onChange={(event) => pick(of[+event.target.value]!, true)} />
          <b>{on}</b>
        </>
      ) : (
        <Segment of={of.map((one) => [one, one] as const)} on={on} pick={(one) => pick(one, false)} name={name} />
      )}
    </div>
  )
}

/**
 * A button that opens a small panel under it, over all there is, whatever it is in. It closes on Escape, which a dialog
 * that it is in then does not see, on a click elsewhere, and when *children* say so, and the button has the focus again. With *on*, what the button is on opens the
 * panel too, wherever no other button is, and the panel is under all of it.
 */
export function Menu({ button, className, title, name, disabled, on, children }: MenuProps) {
  const [open, setOpen] = useState(false)
  const opener = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const isUp = useRef(false)
  useLayoutEffect(() => {
    if (!open) return
    panel.current!.showPopover()
    const { top, bottom } = (on ?? opener).current!.getBoundingClientRect()
    isUp.current = panel.current!.offsetHeight > window.innerHeight - bottom - 13 && top > window.innerHeight - bottom
    panel.current!.querySelector<HTMLElement>('a, button, input')?.focus()
  }, [open, on])
  // What is chosen in it can change how large it is, and where the button is. So it is placed again, on the side that it opened on.
  useLayoutEffect(() => {
    if (!open) return
    const box = (on ?? opener).current!.getBoundingClientRect()
    const pop = panel.current!
    pop.style.left = `${Math.max(8, Math.min(box.left, window.innerWidth - pop.offsetWidth - 8))}px`
    pop.style.maxHeight = `${(isUp.current ? box.top : window.innerHeight - box.bottom) - 13}px`
    pop.style.top = isUp.current ? 'auto' : `${box.bottom + 5}px`
    pop.style.bottom = isUp.current ? `${window.innerHeight - box.top + 5}px` : 'auto'
  })
  useEffect(() => {
    const whole = on?.current
    if (!whole) return
    const toggle = (event: Event) => !(event.target as Element).closest('button, .pop') && setOpen((open) => !open)
    whole.addEventListener('click', toggle)
    return () => whole.removeEventListener('click', toggle)
  }, [on])
  useEffect(() => {
    if (!open) return
    const isIn = (target: Element) => panel.current?.contains(target) || opener.current?.contains(target) || (on?.current?.contains(target) && !target.closest('button'))
    const close = (event: Event) => {
      if (event instanceof KeyboardEvent ? event.key === 'Escape' : !isIn(event.target as Element)) {
        setOpen(false)
        if (event instanceof KeyboardEvent) (event.preventDefault(), opener.current?.focus())
      }
    }
    document.addEventListener('keydown', close)
    document.addEventListener('pointerdown', close)
    return () => {
      document.removeEventListener('keydown', close)
      document.removeEventListener('pointerdown', close)
    }
  }, [open, on])
  return (
    <>
      <button ref={opener} type="button" className={className} title={title} aria-label={name} aria-haspopup="true" aria-expanded={open} disabled={disabled} onClick={() => setOpen(!open)}>
        {button}
      </button>
      {open && (
        <div className="pop" ref={panel} popover="manual">
          {children(() => (setOpen(false), opener.current?.focus()))}
        </div>
      )}
    </>
  )
}
interface MenuProps {
  button: ReactNode
  className?: string
  title?: string
  name?: string
  disabled?: boolean
  on?: RefObject<HTMLElement | null>
  children: (close: () => void) => ReactNode
}

/** A panel over the page. Escape and a click beside it close it. */
export function Dialog({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => dialog.current?.showModal(), [])
  return (
    <dialog ref={dialog} aria-label={title} onClose={close} onClick={(event) => event.target === dialog.current && dialog.current.close()}>
      <div className="inside">
        <header className="head">
          <h2>{title}</h2>
          <button className="plain" onClick={() => dialog.current?.close()}>
            Close
          </button>
        </header>
        {children}
      </div>
    </dialog>
  )
}
