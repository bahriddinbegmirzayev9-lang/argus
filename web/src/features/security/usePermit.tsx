import { useState } from 'react'
import { api, type Permissions } from '../../api/client'
import { creator, useCreatorUntil } from '../../state/creator'
import { loosens, permissions, permit } from '../../state/permissions'
import { useAct } from '../../state/useAct'
import { AskForMode } from './AskForMode'

/** Carries out a change. If it gives the assistant more, it waits for Creator Mode first. */
export type Permit = (change: () => Promise<unknown>, more: boolean) => void

/** What the assistant may do, for pages where that can be changed. `dialog` has to be shown on them. */
export function usePermit() {
  const { value, failed } = permissions.useLoaded()
  creator.useLoaded()
  const creatorOn = useCreatorUntil() !== null
  const { busy, failed: refused, act } = useAct()
  /** A change that waits until Creator Mode is on. */
  const [wanted, setWanted] = useState<(() => Promise<unknown>) | null>(null)

  const change: Permit = (work, more) => {
    if (more && !creatorOn) setWanted(() => work)
    else void act(() => permit(work, more))
  }
  const set = (values: Partial<Permissions>) => {
    if (!value) return
    const before = value.permissions
    const after = { ...before, ...values }
    change(() => api.setPermissions(after), loosens(before, after))
  }
  const dialog = (
    <AskForMode
      open={wanted !== null}
      onClose={() => setWanted(null)}
      onReady={() => {
        const work = wanted
        setWanted(null)
        if (work) void act(() => permit(work, true))
      }}
    />
  )
  return { overview: value, busy, trouble: refused ?? (value ? null : failed), change, set, dialog }
}
