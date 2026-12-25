import { useEffect, useState } from 'react'
import { codeOf, type ErrorCode } from '../api/client'
import { noteFailure } from './server'

/** Something that belongs to a page and is read when it is shown. `what` says what it is, and null means nothing. */
export function useRead<T>(
  read: (signal: AbortSignal) => Promise<T>,
  what: string | null,
): { value: T | null; failed: ErrorCode | null } {
  const [found, setFound] = useState<{ what: string; value: T | null; failed: ErrorCode | null } | null>(null)
  useEffect(() => {
    if (what === null) return
    const leaving = new AbortController()
    read(leaving.signal).then(
      (value) => !leaving.signal.aborted && setFound({ what, value, failed: null }),
      (error: unknown) => {
        if (!leaving.signal.aborted) setFound({ what, value: null, failed: noteFailure(codeOf(error)) })
      },
    )
    return () => leaving.abort()
    // `read` is made anew each time. What it reads is said by `what`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [what])
  return found?.what === what ? found : { value: null, failed: null }
}
