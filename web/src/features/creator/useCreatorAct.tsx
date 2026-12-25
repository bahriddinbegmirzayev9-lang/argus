import { useState } from 'react'
import { asCreator, useCreatorUntil } from '../../state/creator'
import { useAct } from '../../state/useAct'
import { AskForMode } from '../security/AskForMode'

/** Changes that need Creator Mode. While it is off, it is asked for first, with `why`, and then the change is made. */
export function useCreatorAct(why: string) {
  const on = useCreatorUntil() !== null
  const { busy, failed, act, setFailed } = useAct()
  const [wanted, setWanted] = useState<(() => Promise<unknown>) | null>(null)
  const change = (work: () => Promise<unknown>) => {
    if (on) void act(() => asCreator(work()))
    else setWanted(() => work)
  }
  const mode = (
    <AskForMode
      open={wanted !== null}
      text={why}
      onClose={() => setWanted(null)}
      onReady={() => {
        setWanted(null)
        if (wanted) void act(() => asCreator(wanted()))
      }}
    />
  )
  return { busy, failed, act, setFailed, change, mode }
}
