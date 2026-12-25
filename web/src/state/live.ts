import { create } from 'zustand'
import { api, ApiError, codeOf, type ErrorCode, type LiveState } from '../api/client'
import { useSettings } from './settings'

type Ended = NonNullable<LiveState['ended']>

interface Live {
  /** null: it does not watch. */
  sees: LiveState | null
  starting: boolean
  /** Why it has stopped by itself. Not after the user has turned it off here. */
  ended: Ended | null
  problem: ErrorCode | null
}

const OFF: Live = { sees: null, starting: false, ended: null, problem: null }

/** Whether Argus watches the screen. The server does so for as long as this page keeps the connection open. */
export const useLive = create<Live>(() => OFF)

let watching: AbortController | null = null

export function endLive() {
  watching?.abort()
  watching = null
  useLive.setState(OFF, true)
}

export async function startLive() {
  endLive()
  const mine = (watching = new AbortController())
  useLive.setState({ ...OFF, starting: true }, true)
  try {
    let ended: Ended | null = null
    await api.watchScreen(useSettings.getState().language, mine.signal, (sees) => {
      if (mine.signal.aborted) return
      ended = sees.ended
      useLive.setState({ ...OFF, sees: sees.on ? sees : null, ended }, true)
    })
    // The connection may also break without a word.
    if (!mine.signal.aborted) useLive.setState({ ...OFF, ended: ended ?? 'lost' }, true)
  } catch (error) {
    if (mine.signal.aborted) return
    useLive.setState({ ...OFF, problem: error instanceof ApiError ? codeOf(error) : 'offline' }, true)
  } finally {
    if (watching === mine) watching = null
  }
}

export const toggleLive = () => {
  const { sees, starting } = useLive.getState()
  if (sees || starting) endLive()
  else void startLive()
}
