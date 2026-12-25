import { create } from 'zustand'
import { api, codeOf, type AgentTask, type ErrorCode, type PastStep, type Step } from '../api/client'
import { noteFailure } from './server'

/** A list that the server gives page by page, newest first. */
interface Pages<T> {
  /** Null until loaded. */
  items: readonly T[] | null
  next: string | null
  failed: ErrorCode | null
}

function pages<T>(read: (before: string | null) => Promise<{ items: T[]; next: string | null }>, idOf: (item: T) => string) {
  const use = create<Pages<T>>()(() => ({ items: null, next: null, failed: null }))
  /** Raised when something else is wanted, so that a late answer to the old question is ignored. */
  let asked = 0
  const attempt = async (work: () => Promise<Partial<Pages<T>>>) => {
    const mine = ++asked
    try {
      const now = await work()
      if (mine === asked) use.setState({ failed: null, ...now })
    } catch (error) {
      if (mine === asked) use.setState({ failed: noteFailure(codeOf(error)) })
    }
  }
  return {
    use,
    /** The newest. Older ones that were read before stay, unless something is missing in between. */
    load: () =>
      attempt(async () => {
        const page = await read(null)
        const { items: before, next } = use.getState()
        const fresh = new Set(page.items.map(idOf))
        const last = before?.findLastIndex((item) => fresh.has(idOf(item))) ?? -1
        const older = before && last >= 0 ? before.slice(last + 1) : []
        return { items: [...page.items, ...older], next: older.length > 0 ? next : page.next }
      }),
    loadOlder: () =>
      attempt(async () => {
        const { items, next } = use.getState()
        if (!items || !next) return {}
        const page = await read(next)
        return { items: [...items, ...page.items], next: page.next }
      }),
    forget: () => {
      asked++
      use.setState({ items: null, next: null, failed: null })
    },
  }
}

/** Also what the assistant only looked at. */
let everything = false

export const pastSteps = pages<PastStep>(
  async (before) => {
    const { steps, next } = await api.steps(everything, before)
    return { items: steps, next }
  },
  (item) => item.step.id,
)

/** What was read so far is forgotten, because it no longer fits. */
export function wantEverything(wanted: boolean) {
  if (everything === wanted) return
  everything = wanted
  pastSteps.forget()
}

export const tasks = pages<AgentTask>(
  async (before) => {
    const { tasks: items, next } = await api.tasks(before)
    return { items, next }
  },
  (task) => task.id,
)

/** Shows a step that was changed, for example because its effect was taken back. */
export const adoptPastStep = (step: Step) =>
  pastSteps.use.setState(({ items }) => ({
    items: items && items.map((item) => (item.step.id === step.id ? { ...item, step } : item)),
  }))
