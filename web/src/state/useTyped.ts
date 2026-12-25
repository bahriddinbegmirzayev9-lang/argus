import { useEffect, useState } from 'react'
import { codeOf, type ErrorCode } from '../api/client'
import { noteFailure } from './server'

const TYPING_MS = 180

interface Answer<T> {
  value: T | null
  failed: ErrorCode | null
  /** What this is the answer to. */
  text: string
}

/** Asks the server while the user types. The last answer stays until the next one is here. */
export function useTyped<T>(text: string, ask: (text: string, signal: AbortSignal) => Promise<T>): Answer<T> | null {
  const [answer, setAnswer] = useState<Answer<T> | null>(null)
  useEffect(() => {
    if (!text) return
    const leaving = new AbortController()
    const timer = window.setTimeout(() => {
      ask(text, leaving.signal).then(
        (value) => !leaving.signal.aborted && setAnswer({ value, failed: null, text }),
        (error: unknown) => {
          if (!leaving.signal.aborted) setAnswer({ value: null, failed: noteFailure(codeOf(error)), text })
        },
      )
    }, TYPING_MS)
    return () => {
      window.clearTimeout(timer)
      leaving.abort()
    }
  }, [text, ask])
  return text ? answer : null
}
