import { useEffect, useState } from 'react'
import { api, codeOf, type ErrorCode, type Source, type SourceText } from '../../api/client'
import { noteFailure } from '../../state/server'

/** Read again when there is another text to read. */
export function useSourceText({ id, read_at, passages }: Source) {
  const [read, setRead] = useState<{ value: SourceText | null; failed: ErrorCode | null }>({ value: null, failed: null })
  useEffect(() => {
    if (read_at === null) return
    const leaving = new AbortController()
    api.source(id, leaving.signal).then(
      (value) => setRead({ value, failed: null }),
      (error: unknown) => {
        if (!leaving.signal.aborted) setRead({ value: null, failed: noteFailure(codeOf(error)) })
      },
    )
    return () => leaving.abort()
  }, [id, read_at, passages])
  return read
}
