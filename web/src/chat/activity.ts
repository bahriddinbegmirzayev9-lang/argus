import { create } from 'zustand'
import { api, codeOf, type ActiveRun } from '../api/client'
import { useLearning, watchWork } from '../state/learning'
import { noteFailure } from '../state/server'
import { useWork } from '../state/work'
import { useTalk } from './talk'

/** Answers being written anywhere, also in conversations that are not on screen. */
interface Activity {
  runs: ActiveRun[]
  /** Answers that were finished while the user was elsewhere, newest first. */
  ready: { id: string; title: string }[]
}

export const useActivity = create<Activity>()(() => ({ runs: [], ready: [] }))

const POLL_MS = 2500
let timer = 0
/** After "stop everything", what was running then no longer counts. */
let stoppedAt = 0

export async function refreshActivity(): Promise<void> {
  window.clearTimeout(timer)
  let runs: ActiveRun[]
  try {
    runs = await api.runs()
  } catch (error) {
    noteFailure(codeOf(error))
    return
  }
  const before = useActivity.getState()
  const onScreen = useTalk.getState().id
  const running = new Set(runs.map((run) => run.id))
  const finished = before.runs
    .filter((run) => !running.has(run.id) && run.conversation_id !== onScreen && run.started_at > stoppedAt)
    .map((run) => ({ id: run.conversation_id, title: run.title }))
  const names = new Set(finished.map((item) => item.id))
  useActivity.setState({
    runs: runs.filter((run) => run.started_at > stoppedAt),
    ready: [...finished, ...before.ready.filter((item) => !names.has(item.id))].slice(0, 3),
  })
  // The answer on screen is followed word by word. Only the others need asking about.
  window.clearTimeout(timer)
  if (runs.some((run) => run.conversation_id !== onScreen)) {
    timer = window.setTimeout(() => void refreshActivity(), POLL_MS)
  }
}

export const stopAsking = () => window.clearTimeout(timer)

/** This answer was finished on screen, so there is nothing to announce later. */
export const finishedOnScreen = (id: string) => {
  const { runs } = useActivity.getState()
  if (runs.some((run) => run.id === id)) useActivity.setState({ runs: runs.filter((run) => run.id !== id) })
}

/** The user has seen this conversation. */
export const seen = (id: string) => {
  const { ready } = useActivity.getState()
  if (ready.some((item) => item.id === id)) useActivity.setState({ ready: ready.filter((item) => item.id !== id) })
}

/** Whether a model does something that the user waits for. Reading for the library goes on beside it. */
export function modelsBusy(): boolean {
  const { live, learning } = useTalk.getState()
  return live !== null || learning || useWork.getState().running.length > 0 || useActivity.getState().runs.length > 0
}

/** Stops everything that a model does: answers here and in the background, learning, and commands. */
export async function stopModels(library: boolean): Promise<void> {
  const reading = library && useLearning.getState().works.length > 0
  if (!modelsBusy() && !reading) return
  const { live } = useTalk.getState()
  stoppedAt = Date.now()
  useActivity.setState({ runs: [] })
  useWork.setState({ running: [] })
  useTalk.setState({ live: live && { ...live, stopping: true }, learning: false })
  if (reading) useLearning.setState({ works: [] })
  try {
    await api.stopAll(library)
    if (reading) void watchWork()
  } catch (error) {
    stoppedAt = 0
    noteFailure(codeOf(error))
    useTalk.setState((s) => ({ live: s.live && { ...s.live, stopping: false } }))
  }
}
