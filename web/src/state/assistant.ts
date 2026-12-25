import { create } from 'zustand'
import type { ErrorCode } from '../api/client'

/**
 * The assistant's state. Everything on screen that shows what the assistant is
 * doing, including the 3D core, reads this and nothing else.
 */
export const ASSISTANT_STATES = [
  'idle',
  'listening',
  'processing',
  'thinking',
  'planning',
  'executing',
  'answering',
  'speaking',
  'learning',
  'awaiting_permission',
  'error',
] as const

export type AssistantState = (typeof ASSISTANT_STATES)[number]

/** Codes, not sentences: the interface translates them. */
export type DetailCode =
  | ErrorCode
  | 'mic_permission'
  | 'mic_on'
  | 'mic_denied'
  | 'mic_missing'
  | 'mic_failed'
  | 'sound_test'
  | 'sound_failed'

export type AssistantEvent =
  | { type: 'LISTEN'; detail?: DetailCode }
  | { type: 'INPUT' }
  | { type: 'THINK' }
  | { type: 'PLAN' }
  | { type: 'EXECUTE' }
  | { type: 'PROGRESS'; value: number }
  | { type: 'ANSWER' }
  | { type: 'SPEAK'; detail?: DetailCode }
  | { type: 'LEARN' }
  | { type: 'REQUEST_PERMISSION'; detail?: DetailCode }
  | { type: 'GRANT' }
  | { type: 'DENY' }
  | { type: 'FINISH' }
  | { type: 'FAIL'; detail?: DetailCode }
  | { type: 'STOP' }

export interface Snapshot {
  state: AssistantState
  /** 0 to 1 while executing, otherwise null. */
  progress: number | null
  detail: DetailCode | null
  /** Where a granted permission returns to. */
  resume: AssistantState | null
}

export const INITIAL: Snapshot = { state: 'idle', progress: null, detail: null, resume: null }

type Moving = Exclude<
  AssistantEvent['type'],
  'PROGRESS' | 'GRANT' | 'DENY' | 'FINISH' | 'FAIL' | 'STOP'
>

/** Which states each event may start from. Anything not listed is refused. */
const ALLOWED: Record<Moving, { to: AssistantState; from: readonly AssistantState[] }> = {
  // Listening may begin while speaking: that is how the user interrupts.
  LISTEN: { to: 'listening', from: ['idle', 'speaking', 'learning', 'awaiting_permission', 'error'] },
  INPUT: {
    to: 'processing',
    from: ['idle', 'listening', 'thinking', 'planning', 'executing', 'answering', 'speaking', 'learning', 'error'],
  },
  THINK: { to: 'thinking', from: ['processing', 'planning', 'executing', 'answering'] },
  PLAN: { to: 'planning', from: ['processing', 'thinking', 'executing', 'answering'] },
  EXECUTE: { to: 'executing', from: ['processing', 'thinking', 'planning', 'answering'] },
  // Answering is writing text. Speaking is kept for real sound.
  ANSWER: { to: 'answering', from: ['processing', 'thinking', 'planning', 'executing'] },
  SPEAK: { to: 'speaking', from: ['idle', 'processing', 'thinking', 'planning', 'executing', 'answering', 'learning'] },
  LEARN: { to: 'learning', from: ['idle', 'processing', 'thinking', 'executing', 'answering', 'speaking', 'error'] },
  REQUEST_PERMISSION: {
    to: 'awaiting_permission',
    from: ['idle', 'processing', 'thinking', 'planning', 'executing', 'answering', 'learning', 'error'],
  },
}

const clamp01 = (n: number) => Math.min(1, Math.max(0, n))

/** Pure transition function. Returns null when the event is not allowed now. */
export function transition(current: Snapshot, event: AssistantEvent): Snapshot | null {
  switch (event.type) {
    case 'STOP':
      return current.state === 'idle' ? null : INITIAL
    case 'FAIL':
      return { ...INITIAL, state: 'error', detail: event.detail ?? null }
    case 'FINISH':
      return current.state === 'idle' || current.state === 'awaiting_permission' ? null : INITIAL
    case 'PROGRESS':
      if (current.state !== 'executing' || Number.isNaN(event.value)) return null
      return { ...current, progress: clamp01(event.value) }
    case 'GRANT':
      if (current.state !== 'awaiting_permission') return null
      return { ...current, state: current.resume ?? 'idle', detail: null, resume: null }
    case 'DENY':
      return current.state === 'awaiting_permission' ? INITIAL : null
    default: {
      const rule = ALLOWED[event.type]
      if (!rule.from.includes(current.state)) return null
      const asking = rule.to === 'awaiting_permission'
      return {
        state: rule.to,
        // A pause for permission must not lose the progress already made.
        progress: rule.to === 'executing' ? 0 : asking ? current.progress : null,
        detail: 'detail' in event ? (event.detail ?? null) : null,
        resume: asking ? (current.state === 'error' ? 'idle' : current.state) : null,
      }
    }
  }
}

export interface LogEntry {
  id: number
  at: number
  from: AssistantState
  to: AssistantState
  detail: DetailCode | null
}

const LOG_LIMIT = 100

interface AssistantStore extends Snapshot {
  since: number
  log: LogEntry[]
  /** Shows a state on the core without the assistant being in it. */
  preview: AssistantState | null
  dispatch: (event: AssistantEvent) => boolean
  setPreview: (state: AssistantState | null) => void
}

let nextId = 1

export const useAssistant = create<AssistantStore>()((set, get) => ({
  ...INITIAL,
  since: Date.now(),
  log: [],
  preview: null,
  dispatch(event) {
    const current = get()
    const next = transition(current, event)
    if (!next) return false
    if (next.state === current.state) {
      set(next)
      return true
    }
    const at = Date.now()
    const entry: LogEntry = {
      id: nextId++,
      at,
      from: current.state,
      to: next.state,
      detail: next.detail,
    }
    // Real activity always wins over a preview.
    set({ ...next, since: at, preview: null, log: [entry, ...current.log].slice(0, LOG_LIMIT) })
    return true
  },
  setPreview: (preview) => set({ preview }),
}))

/** What the core should display right now. */
export const selectShown = (s: AssistantStore) => s.preview ?? s.state
