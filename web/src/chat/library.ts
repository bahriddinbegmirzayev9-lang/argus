import { create } from 'zustand'
import { api, codeOf, type ConversationChange, type ErrorCode, type GroupCount, type Summary } from '../api/client'
import { noteFailure } from '../state/server'
import { adopt, open, useTalk } from './talk'

export interface Filter {
  archived: boolean
  group: string | null
}

/** The list of conversations. */
interface Library {
  filter: Filter
  /** Null until loaded. */
  items: Summary[] | null
  next: string | null
  groups: GroupCount[]
  failed: ErrorCode | null
  /** The few newest ones, for the start page. */
  recent: Summary[]
}

export const useLibrary = create<Library>()(() => ({
  filter: { archived: false, group: null },
  items: null,
  next: null,
  groups: [],
  failed: null,
  recent: [],
}))

/** The server's order: pinned first, then the newest. */
const inOrder = (a: Summary, b: Summary) => Number(b.pinned) - Number(a.pinned) || b.updated_at - a.updated_at

/** Raised with every new list, so a slow answer to an old question is ignored. */
let asked = 0

export async function list(filter: Filter = useLibrary.getState().filter): Promise<void> {
  const mine = ++asked
  const changed = filter !== useLibrary.getState().filter
  useLibrary.setState({ filter, failed: null, ...(changed ? { items: null, next: null } : {}) })
  try {
    const [page, groups] = await Promise.all([api.conversations(filter), api.groups()])
    if (mine === asked) useLibrary.setState({ items: page.conversations, next: page.next, groups })
  } catch (error) {
    if (mine === asked) useLibrary.setState({ failed: noteFailure(codeOf(error)) })
  }
}

export async function listMore(): Promise<void> {
  const { filter, items, next } = useLibrary.getState()
  if (!next || !items) return
  const mine = ++asked
  try {
    const page = await api.conversations({ ...filter, after: next })
    if (mine !== asked) return
    const known = new Set(items.map((item) => item.id))
    useLibrary.setState({
      items: [...items, ...page.conversations.filter((c) => !known.has(c.id))],
      next: page.next,
    })
  } catch (error) {
    if (mine === asked) useLibrary.setState({ failed: noteFailure(codeOf(error)) })
  }
}

export async function listRecent(): Promise<void> {
  try {
    useLibrary.setState({ recent: (await api.conversations()).conversations.slice(0, 3) })
  } catch (error) {
    noteFailure(codeOf(error))
  }
}

/** Changes a conversation everywhere it is shown. Throws an ApiError if it failed. */
export async function changeConversation(id: string, wanted: ConversationChange): Promise<void> {
  const changed = await api.change(id, wanted)
  adopt(changed)
  const { filter, items } = useLibrary.getState()
  const fits = changed.archived === filter.archived && (!filter.group || changed.group === filter.group)
  useLibrary.setState({
    items:
      items &&
      (fits
        ? items.map((item) => (item.id === id ? changed : item)).sort(inOrder)
        : items.filter((item) => item.id !== id)),
  })
  if ('group' in wanted || 'archived' in wanted) useLibrary.setState({ groups: await api.groups() })
}

/** Deletes a conversation for good, and with `forget` also what was remembered from it. */
export async function removeConversation(id: string, forget = false): Promise<void> {
  await api.remove(id, forget)
  useLibrary.setState(({ items, recent }) => ({
    items: items && items.filter((item) => item.id !== id),
    recent: recent.filter((item) => item.id !== id),
  }))
  if (useTalk.getState().id === id) await open(null)
}
