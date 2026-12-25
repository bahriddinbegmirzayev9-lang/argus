import { useEffect } from 'react'
import { api } from '../api/client'
import { useActivity } from '../chat/activity'
import { useTalk } from '../chat/talk'
import { resource } from './resource'

/** Steps that nobody but the user can allow, in every conversation. */
export const waiting = resource(api.waiting)

/** Loads them, and again whenever an answer somewhere begins or stops waiting for the user. */
export function useWaiting() {
  const elsewhere = useActivity((s) =>
    s.runs
      .filter((run) => run.phase === 'asking')
      .map((run) => run.step?.id ?? run.id)
      .join(' '),
  )
  const here = useTalk((s) => s.live?.steps.find((step) => step.status === 'asking')?.id)
  useEffect(() => {
    void waiting.load()
  }, [elsewhere, here])
  return waiting.use()
}
