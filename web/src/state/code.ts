import { useEffect } from 'react'
import { create } from 'zustand'
import { api, codeOf, type CodeChange, type CodeTrial } from '../api/client'
import { say } from '../app/ui'
import { useT } from '../i18n'
import { resource } from './resource'
import { noteFailure, useServer } from './server'

/** The program itself: changes that are being made to it, and its versions. */
export const code = resource(api.code)

export type Way = 'working' | 'checking' | 'trial' | 'empty' | 'trouble' | 'outdated' | 'untested' | 'failed' | 'ready' | 'gone'

/** How far a change has come. */
export function wayOf(change: CodeChange): Way {
  if (change.status !== 'open') return 'gone'
  if (change.on_trial) return 'trial'
  if (change.checking) return 'checking'
  if (change.working) return 'working'
  if (change.files.length === 0) return 'empty'
  if (change.trouble && change.checks) return 'trouble'
  if (change.outdated) return 'outdated'
  if (!change.checks) return 'untested'
  return change.checks.every((check) => check.passed) ? 'ready' : 'failed'
}

/** Whether exactly these files have passed everything, and fit the program as it is now. */
export const canInstall = (change: CodeChange): boolean =>
  change.status === 'open' &&
  !change.on_trial &&
  !change.working &&
  !change.checking &&
  !change.outdated &&
  change.files.length > 0 &&
  (change.checks?.every((check) => check.passed) ?? false)

/** How long the server needs at most to begin with the checks. */
const BEGUN_MS = 300

/** Runs all checks. The reply comes only when they are done, so the page looks how far they are in the meantime. */
export async function check(id: string): Promise<void> {
  const first = window.setTimeout(() => void code.load(), BEGUN_MS)
  try {
    await code.alter(api.checkChange(id))
  } finally {
    window.clearTimeout(first)
  }
}

interface Restart {
  /** Another version of the program that nobody has confirmed yet. */
  trial: CodeTrial | null
  /** While the server is to start again: when the one that ends now was started. */
  leaving: number | null
}

export const useRestart = create<Restart>()(() => ({ trial: null, leaving: null }))

/** The server ends with this and starts again with other code, on trial at first. */
export async function restartWith(change: () => Promise<unknown>): Promise<void> {
  const { started_at } = await api.status()
  await change()
  useRestart.setState({ leaving: started_at })
}

/** Decides about the version on trial. */
export async function decideTrial(keep: boolean): Promise<void> {
  if (keep) {
    await api.keepVersion()
    useRestart.setState({ trial: null })
  } else {
    const { started_at } = await api.status()
    await api.rejectVersion()
    useRestart.setState({ trial: null, leaving: started_at })
  }
  void code.load()
}

/** The page that the server gives out now is not the one that runs here. */
async function isOld(): Promise<boolean> {
  const mine = document.querySelector<HTMLScriptElement>('script[type="module"][src]')?.getAttribute('src')
  if (!mine) return false
  const response = await fetch('/', { cache: 'no-store' })
  return response.ok && !(await response.text()).includes(mine)
}

const LOOK_MS = 1000
const LOOK_ON_TRIAL_MS = 5000

/** What the page still has to say after it was loaded again. */
const WENT_BACK = 'zehn.went-back'

/** Notices that the server has started again with other code, and that a version is on trial. */
export function useRestarts() {
  const t = useT()
  const online = useServer((s) => s.online)
  const trial = useRestart((s) => s.trial !== null)
  const leaving = useRestart((s) => s.leaving !== null)
  const { wentBack } = t.code.trial
  useEffect(() => {
    if (sessionStorage.getItem(WENT_BACK) === null) return
    sessionStorage.removeItem(WENT_BACK)
    say(wentBack)
  }, [wentBack])
  useEffect(() => {
    if (online === null) return
    let left = false
    const look = async () => {
      try {
        const status = await api.status()
        if (left) return
        const before = useRestart.getState()
        const arrived = before.leaving !== null && status.started_at !== before.leaving
        useRestart.setState({ trial: status.trial, leaving: arrived || status.trial ? null : before.leaving })
        const back = status.trial === null && (before.trial !== null || arrived)
        if (!arrived && !back && before.trial?.number === status.trial?.number) return
        if (await isOld()) {
          if (back) sessionStorage.setItem(WENT_BACK, 'yes')
          window.location.reload()
        } else if (back) say(wentBack)
        void code.load()
      } catch (error) {
        noteFailure(codeOf(error))
      }
    }
    if (online) void look()
    if (!trial && !leaving) return () => void (left = true)
    const timer = window.setInterval(() => void look(), leaving ? LOOK_MS : LOOK_ON_TRIAL_MS)
    return () => {
      left = true
      window.clearInterval(timer)
    }
  }, [online, trial, leaving, wentBack])
}
