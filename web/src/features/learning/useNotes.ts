import { useCallback, useEffect, useState } from 'react'
import { api, codeOf, type ErrorCode, type Note } from '../../api/client'
import { learned, sources } from '../../state/learning'
import { noteFailure } from '../../state/server'

export interface About {
  source_id?: string
  topic_id?: string
  /** Only what the user has to decide about. */
  waiting?: boolean
}

/** Everything that lists of sources and of statements show may have changed. */
export const reloadAll = () => Promise.all([sources.load(), learned.load()])

export type Alter = <R>(change: Promise<R>) => Promise<R>

/** The statements of a source or a topic. `version` is anything that changes when there may be others. */
export function useNotes({ source_id, topic_id, waiting }: About, version?: unknown) {
  const key = `${source_id} ${topic_id} ${waiting}`
  const [read, setRead] = useState<{ key: string; notes: Note[] | null; failed: ErrorCode | null } | null>(null)
  /** Raised to read them again. */
  const [round, setRound] = useState(0)
  useEffect(() => {
    const leaving = new AbortController()
    api.notes({ source_id, topic_id, waiting }, leaving.signal).then(
      (notes) => setRead({ key, notes, failed: null }),
      (error: unknown) => {
        if (!leaving.signal.aborted) setRead({ key, notes: null, failed: noteFailure(codeOf(error)) })
      },
    )
    return () => leaving.abort()
  }, [key, source_id, topic_id, waiting, version, round])
  /** Shows what a change led to, here and in the lists. Throws an ApiError if it was not accepted. */
  const alter: Alter = useCallback(async (change) => {
    const result = await change
    setRound((n) => n + 1)
    await reloadAll()
    return result
  }, [])
  const shown = read?.key === key ? read : null
  return { notes: shown?.notes ?? null, failed: shown?.failed ?? null, alter }
}
