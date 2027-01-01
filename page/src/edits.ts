/** What was changed in the page and is in no file yet. It outlives a look at another tab, and closing the page asks first. */
import { useState } from 'react'

export interface Edit {
  /** The file as it was when it was read, to say so when it is saved, or `null` where there was none. */
  digest: string | null
  /** The steps that led here, of an edit that keeps them. Without any it is what the file says. */
  past?: readonly unknown[]
}

export const edits = new Map<string, Edit>()
window.addEventListener('beforeunload', (event) => [...edits.values()].some(({ past }) => past?.length !== 0) && event.preventDefault())

/** The edit of one file, and what replaces it. */
export function useEdit<E extends Edit>(file: string) {
  const [edit, setEdit] = useState((edits.get(file) as E | undefined) ?? null)
  const change = (next: E | null) => {
    if (next) edits.set(file, next)
    else edits.delete(file)
    setEdit(next)
  }
  return [edit, change] as const
}

/** An edit that is taken back and done again step by step. */
export interface SteppedEdit<S> extends Edit {
  past: S[]
  now: S
  next: S[]
  /** What the last step was of, where more of the same belongs to it: the letters typed into one field are one step. */
  of: string | null
}

/** One step on. What is put back as it was before the step is no step. */
export function stepped<S>({ digest, past, now: last, of: before }: SteppedEdit<S>, now: S, of: string | null): SteppedEdit<S> {
  const steps = of !== null && of === before ? past : [...past, last]
  return JSON.stringify(steps.at(-1)) === JSON.stringify(now) ? { digest, past: steps.slice(0, -1), now: steps.at(-1)!, next: [], of: null } : { digest, past: steps, now, next: [], of }
}

/** The step before, and the step after, which there has to be. */
export const undone = <S>({ digest, past, now, next }: SteppedEdit<S>): SteppedEdit<S> => ({ digest, past: past.slice(0, -1), now: past.at(-1)!, next: [now, ...next], of: null })
export const redone = <S>({ digest, past, now, next }: SteppedEdit<S>): SteppedEdit<S> => ({ digest, past: [...past, now], now: next[0]!, next: next.slice(1), of: null })
