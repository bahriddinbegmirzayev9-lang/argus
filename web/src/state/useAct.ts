import { useCallback, useState } from 'react'
import { codeOf, type ErrorCode } from '../api/client'
import { noteFailure } from './server'

/** Carries out one thing at a time for a part of a page, which shows why the last one failed. */
export function useAct() {
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState<ErrorCode | null>(null)
  /** Resolves to whether it worked. */
  const act = useCallback(async (work: () => Promise<unknown>): Promise<boolean> => {
    setBusy(true)
    setFailed(null)
    try {
      await work()
      return true
    } catch (error) {
      setFailed(noteFailure(codeOf(error)))
      return false
    } finally {
      setBusy(false)
    }
  }, [])
  return { busy, failed, act, setFailed }
}
