import { create } from 'zustand'
import { api, codeOf, type ErrorCode, type JournalEntry } from '../api/client'
import { noteFailure } from './server'

/** What was changed, by whom and when, newest first. The server never forgets an entry; here are the ones read so far. */
interface Journal {
  /** Null until loaded. */
  entries: JournalEntry[] | null
  /** Where older entries go on, or null if there are none. */
  next: string | null
  failed: ErrorCode | null
}

export const useJournal = create<Journal>()(() => ({ entries: null, next: null, failed: null }))

const attempt = async (work: () => Promise<Partial<Journal>>) => {
  try {
    useJournal.setState({ failed: null, ...(await work()) })
  } catch (error) {
    useJournal.setState({ failed: noteFailure(codeOf(error)) })
  }
}

/** Reads the newest entries. Older ones that were read before stay, unless something is missing in between. */
export const loadJournal = () =>
  attempt(async () => {
    const page = await api.journal()
    const { entries: before, next } = useJournal.getState()
    const fresh = new Set(page.entries.map((entry) => entry.id))
    const joins = before?.some((entry) => fresh.has(entry.id))
    if (!before || !joins) return { entries: page.entries, next: page.next }
    const older = before.slice(before.findLastIndex((entry) => fresh.has(entry.id)) + 1)
    return { entries: [...page.entries, ...older], next: older.length > 0 ? next : page.next }
  })

export const loadOlder = () =>
  attempt(async () => {
    const { entries, next } = useJournal.getState()
    if (!entries || !next) return {}
    const page = await api.journal(next)
    return { entries: [...entries, ...page.entries], next: page.next }
  })

/** An entry changes only in one way: it can be taken back. */
export const replaceEntry = (changed: JournalEntry) =>
  useJournal.setState(({ entries }) => ({
    entries: entries && entries.map((entry) => (entry.id === changed.id ? changed : entry)),
  }))
