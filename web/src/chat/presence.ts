import type { Phase, PlanItem } from '../api/client'
import { useAssistant, type AssistantEvent, type AssistantState } from '../state/assistant'
import { stopWatching, useLearning, watchWork } from '../state/learning'
import { lookAgain, noteFailure, useServer } from '../state/server'
import { useWork } from '../state/work'
import { finishedOnScreen, refreshActivity, stopAsking, useActivity } from './activity'
import { reload, useTalk } from './talk'

const STATE = {
  waiting: 'processing',
  loading: 'processing',
  retrying: 'processing',
  thinking: 'thinking',
  writing: 'answering',
  // The model writes down what it wants to have done.
  preparing: 'planning',
  acting: 'executing',
  asking: 'awaiting_permission',
  // While it rests, nothing happens.
  paused: null,
  learning: 'learning',
} as const satisfies Record<Phase, AssistantState | null>

type Ours = NonNullable<(typeof STATE)[Phase]>
const OURS: readonly (AssistantState | null)[] = Object.values(STATE)

const EVENT = {
  processing: 'INPUT',
  thinking: 'THINK',
  planning: 'PLAN',
  executing: 'EXECUTE',
  answering: 'ANSWER',
  awaiting_permission: 'REQUEST_PERMISSION',
  learning: 'LEARN',
} as const satisfies Record<Ours, AssistantEvent['type']>

/** How much of a plan is done, from 0 to 1. Null without a plan. */
export function doneOf(plan: readonly PlanItem[]): number | null {
  const wanted = plan.filter((item) => item.state !== 'dropped')
  return wanted.length > 0 ? wanted.filter((item) => item.state === 'done').length / wanted.length : null
}

/** The answer on screen comes first, then any other. An answer that is being stopped no longer counts. */
function currentState(): Ours | null {
  const { id, live, learning } = useTalk.getState()
  // Without a connection nobody knows whether it is still being written.
  if (live && !live.stopping) return STATE[live.connected ? live.phase : 'waiting']
  const others = useActivity.getState().runs.filter((run) => run.conversation_id !== id)
  // Whoever needs the user comes first.
  const elsewhere = others.find((run) => run.phase === 'asking') ?? others[0]
  if (elsewhere) return STATE[elsewhere.phase]
  const asked = useWork.getState().running.at(-1)
  if (asked) return asked.state
  return learning || useLearning.getState().works.some((one) => one.work.state === 'running') ? 'learning' : null
}

/** Moves the assistant, and with it the core, to the state that matches what the models are doing. */
function reflect() {
  const { state, detail, dispatch } = useAssistant.getState()
  const wanted = currentState()
  // The browser may also ask for something, such as the microphone. That question is not about an answer.
  const ours = OURS.includes(state) && detail !== 'mic_permission'
  if (state !== wanted) {
    if (ours && state === 'awaiting_permission') dispatch({ type: 'DENY' })
    if (!wanted) {
      if (ours) dispatch({ type: 'FINISH' })
      return
    }
    // The microphone, a question of the browser and sound are shown first.
    if (!ours && state !== 'idle' && state !== 'error') return
    if (!dispatch({ type: EVENT[wanted] })) {
      dispatch({ type: 'INPUT' })
      dispatch({ type: EVENT[wanted] })
    }
  }
  if (wanted === 'executing') {
    const done = doneOf(useTalk.getState().live?.plan ?? [])
    if (done !== null && done !== useAssistant.getState().progress) dispatch({ type: 'PROGRESS', value: done })
  }
}

/** An answer goes on when its conversation is left. From here on it is looked after in the background. */
function leaveBehind({ conversation, live }: ReturnType<typeof useTalk.getState>) {
  if (!conversation || !live || live.stopping) return
  const { runs } = useActivity.getState()
  const model = conversation.messages.at(-1)
  const run = {
    id: live.id,
    conversation_id: conversation.id,
    title: conversation.title,
    model: `${model?.provider}/${model?.model}`,
    phase: live.phase,
    started_at: model?.created_at ?? live.since,
    plan: [...live.plan],
    step: live.steps.find((step) => step.status === 'asking' || step.status === 'running') ?? null,
  }
  useActivity.setState({ runs: [...runs.filter((other) => other.id !== run.id), run] })
}

/** Connects the chat to the assistant's state. Returns a function that disconnects it. */
export function startPresence(): () => void {
  const stop = [
    useTalk.subscribe((now, before) => {
      if (before.live && !now.live && now.id === before.id) {
        finishedOnScreen(before.live.id)
        const ended = now.conversation?.messages.find((m) => m.id === before.live?.id)
        if (ended?.status === 'failed') {
          useAssistant.getState().dispatch({ type: 'FAIL', detail: noteFailure(ended.error ?? 'internal') })
          return
        }
        lookAgain()
      }
      if (now.id !== before.id) {
        leaveBehind(before)
        // What went wrong there is said there.
        const { state, dispatch } = useAssistant.getState()
        if (state === 'error') dispatch({ type: 'STOP' })
        void refreshActivity()
      }
      reflect()
    }),
    useActivity.subscribe(reflect),
    useWork.subscribe(reflect),
    useLearning.subscribe(reflect),
    useAssistant.subscribe((now, before) => {
      if (now.state !== before.state && now.state === 'idle') reflect()
    }),
    useServer.subscribe((now, before) => {
      if (!now.online || before.online !== false) return
      void refreshActivity()
      void watchWork()
      if (useTalk.getState().failed === 'offline') void reload()
    }),
  ]
  const visible = () => {
    if (!document.hidden) void refreshActivity()
  }
  document.addEventListener('visibilitychange', visible)
  void refreshActivity()
  void watchWork()
  return () => {
    stop.forEach((end) => end())
    stopAsking()
    stopWatching()
    document.removeEventListener('visibilitychange', visible)
  }
}
