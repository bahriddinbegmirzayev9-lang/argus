import { create } from 'zustand'
import {
  api,
  ApiError,
  codeOf,
  follow,
  type Conversation,
  type ErrorCode,
  type Memory,
  type Message,
  type NewMessage,
  type Phase,
  type PlanItem,
  type RunEvent,
  type Step,
} from '../api/client'
import { useAssistant } from '../state/assistant'
import { nextModel, noteFailure, useServer } from '../state/server'
import { useSettings } from '../state/settings'
import { useVoice } from '../state/voice'
import { flow } from './flow'

/** An answer while it is being written. */
export interface Live {
  id: string
  content: string
  reasoning: string
  /** How long the model reasoned, once it has moved on to writing. */
  reasoningMs: number | null
  phase: Phase
  /** When this phase began. */
  since: number
  retry: { attempt: number; attempts: number; code: ErrorCode } | null
  /** What it does besides writing, in the order in which the model has read it. */
  steps: readonly Step[]
  plan: readonly PlanItem[]
  /** The user pressed stop and the server has not confirmed yet. */
  stopping: boolean
  /** The user wants a pause. It begins after the step that goes on. */
  resting: boolean
  /** False while the connection to the server is broken. */
  connected: boolean
}

/** The conversation on screen. The server owns it; this is the copy that is shown. */
interface Talk {
  /** Null on the start page. */
  id: string | null
  conversation: Conversation | null
  /** Why it could not be loaded. */
  failed: ErrorCode | null
  /** Why the last thing the user asked for was not accepted. */
  refused: ErrorCode | null
  live: Live | null
  /** The answer is there, and the server looks for something worth remembering in the question. */
  learning: boolean
}

const START: Talk = { id: null, conversation: null, failed: null, refused: null, live: null, learning: false }

export const useTalk = create<Talk>()(() => START)

/** Text is shown about thirty times a second, however small the pieces that arrive. */
const FLUSH_MS = 33

/** Aborted when something else is shown, which ends loading and following. */
let staying = new AbortController()

function leave(): AbortSignal {
  staying.abort()
  staying = new AbortController()
  return staying.signal
}

/** Shows a conversation, or the start page for null. */
export async function open(id: string | null): Promise<void> {
  const { id: shown, failed } = useTalk.getState()
  if (id === shown && !failed) return
  const signal = leave()
  useTalk.setState({ ...START, id })
  if (id) await load(id, signal)
}

/** Loads the conversation again, for example after the server was away. */
export async function reload(): Promise<void> {
  const { id } = useTalk.getState()
  if (id) await load(id, leave())
}

async function load(id: string, signal: AbortSignal) {
  try {
    const conversation = await api.conversation(id, signal)
    if (!signal.aborted) show(conversation)
  } catch (error) {
    if (!signal.aborted) useTalk.setState({ failed: noteFailure(codeOf(error)), live: null, learning: false })
  }
}

function show(conversation: Conversation) {
  const signal = leave()
  const last = conversation.messages.at(-1)
  const live: Live | null =
    last?.status === 'running'
      ? {
          id: last.id,
          content: last.content,
          reasoning: last.reasoning,
          reasoningMs: null,
          phase: 'waiting',
          since: last.created_at,
          retry: null,
          steps: last.steps,
          plan: last.plan,
          stopping: false,
          resting: false,
          connected: true,
        }
      : null
  useTalk.setState((s) => ({
    id: conversation.id,
    conversation: keepUnchanged(s.conversation, conversation),
    failed: null,
    refused: null,
    live,
    learning: false,
  }))
  if (live) void watch(conversation.id, live.id, signal)
}

/** Messages that did not change stay the same objects, so they are not drawn again. */
function keepUnchanged(before: Conversation | null, now: Conversation): Conversation {
  const known = new Map(before?.messages.map((m) => [m.id, m]))
  const messages = now.messages.map((message) => {
    const old = known.get(message.id)
    return old && JSON.stringify(old) === JSON.stringify(message) ? old : message
  })
  return { ...now, messages }
}

const changeLive = (change: Partial<Live>) =>
  useTalk.setState((s) => ({ live: s.live && { ...s.live, ...change } }))

const changeConversation = (change: (c: Conversation) => Partial<Conversation>) =>
  useTalk.setState((s) => ({ conversation: s.conversation && { ...s.conversation, ...change(s.conversation) } }))

const changeMessages = (change: (message: Message) => Message) =>
  changeConversation(({ messages }) => ({ messages: messages.map(change) }))

/** The steps after one of them has changed. Words of the user move behind what the model has read before them. */
function withStep(steps: readonly Step[], step: Step): readonly Step[] {
  const before = steps.find((other) => other.id === step.id)
  if (!before || (step.tool === 'said' && before.status !== step.status)) {
    return [...steps.filter((other) => other.id !== step.id), step]
  }
  return steps.map((other) => (other.id === step.id ? step : other))
}

/** Shows a step that was changed from outside, for example because its effect was taken back. */
export function adoptStep(step: Step) {
  const has = (steps: readonly Step[]) => steps.some((other) => other.id === step.id)
  useTalk.setState((s) => (s.live && has(s.live.steps) ? { live: { ...s.live, steps: withStep(s.live.steps, step) } } : s))
  changeMessages((m) => (has(m.steps) ? { ...m, steps: [...withStep(m.steps, step)] } : m))
}

/** Follows a running answer and shows it as it grows. */
async function watch(conversationId: string, id: string, signal: AbortSignal) {
  let content = ''
  let reasoning = ''
  let timer = 0
  const flush = () => {
    window.clearTimeout(timer)
    timer = 0
    if (!signal.aborted) changeLive({ content, reasoning })
  }
  const later = () => {
    timer ||= window.setTimeout(flush, FLUSH_MS)
  }

  const receive = (event: RunEvent) => {
    switch (event.type) {
      case 'snapshot': {
        const { message, phase, since } = event
        content = message.content
        reasoning = message.reasoning
        flush()
        const { steps, plan } = message
        changeLive({ phase, since, reasoningMs: phase === 'thinking' ? null : message.reasoning_ms, retry: null, steps, plan })
        break
      }
      case 'step': {
        // The text before it has to be there, because the step has its place in it.
        flush()
        const { live } = useTalk.getState()
        if (live) changeLive({ steps: withStep(live.steps, event.step) })
        break
      }
      case 'plan':
        changeLive({ plan: event.plan })
        break
      case 'recalled':
        changeMessages((m) => (m.id === id ? { ...m, recalled: event.recalled } : m))
        break
      case 'phase': {
        if (event.phase === 'learning') {
          useTalk.setState({ learning: true })
          break
        }
        flush()
        const { live } = useTalk.getState()
        const thought = live?.phase === 'thinking' ? { reasoningMs: event.since - live.since } : {}
        const retry = event.phase === 'retrying' ? {} : { retry: null }
        const resting = event.phase === 'paused' ? { resting: true } : {}
        changeLive({ phase: event.phase, since: event.since, ...thought, ...retry, ...resting })
        break
      }
      case 'retry':
        changeLive({ retry: { attempt: event.attempt, attempts: event.attempts, code: event.code } })
        break
      case 'reasoning':
        reasoning += event.text
        later()
        break
      case 'text':
        content += event.text
        flow.add(event.text.length)
        later()
        break
      case 'done':
        window.clearTimeout(timer)
        finish(event.message)
        break
      case 'title':
        changeConversation(() => ({ title: event.title, title_by: 'model' }))
        break
      case 'learned':
        useTalk.setState({ learning: false })
        changeMessages((m) => ({ ...m, learned: event.learned[m.id] ?? m.learned }))
        break
    }
  }

  try {
    await follow(
      id,
      signal,
      (event) => !signal.aborted && receive(event),
      (connected) => {
        if (signal.aborted) return
        changeLive({ connected })
        if (!connected) noteFailure('offline')
      },
    )
  } catch (error) {
    // The server no longer knows this answer: it was restarted, and has marked it as interrupted.
    if (!signal.aborted && error instanceof ApiError) await load(conversationId, signal)
  } finally {
    window.clearTimeout(timer)
    if (!signal.aborted) useTalk.setState({ learning: false })
  }
}

function finish(message: Message) {
  useTalk.setState(({ conversation }) => ({
    live: null,
    conversation: conversation && {
      ...conversation,
      running: false,
      updated_at: message.finished_at ?? conversation.updated_at,
      messages: conversation.messages.map((m) => (m.id === message.id ? message : m)),
    },
  }))
}

type Choice = Pick<NewMessage, 'model' | 'thinking'>

/**
 * The model that the page shows as the next one, by its name. Left to itself, the server could pick another
 * one than the page has promised, for example send to the cloud what was to stay on this computer.
 */
const choice = (): Choice => {
  const { model, thinking } = useSettings.getState()
  return { model: nextModel(useServer.getState().models, model)?.id ?? model, thinking }
}

/** In a conversation by voice, the microphone stays on. But from here on, the core shows what the model does. */
function turnToModel() {
  const { state, dispatch } = useAssistant.getState()
  if (state === 'listening' && useVoice.getState().mode === 'talk') dispatch({ type: 'INPUT' })
}

/** Runs a request that changes the conversation, and shows the result if the user is still there. */
async function act(request: () => Promise<Conversation>): Promise<string> {
  const at = useTalk.getState().id
  useTalk.setState({ refused: null })
  try {
    const conversation = await request()
    if (useTalk.getState().id === at) show(conversation)
    return conversation.id
  } catch (error) {
    const refused = noteFailure(codeOf(error))
    if (useTalk.getState().id === at) useTalk.setState({ refused })
    throw error
  }
}

/** Takes the message about a refusal away, because the user is doing something about it. */
export function forgetRefusal() {
  if (useTalk.getState().refused) useTalk.setState({ refused: null })
}

export interface Outgoing {
  text: string
  attachments: string[]
  /** The message this one replaces. The old one stays available as another version. */
  replaces?: Message
  /** Whether a new conversation uses the memory. Existing ones know this themselves. */
  usesMemory?: boolean
  /** It was said aloud, and so will be the answer. The model then answers as one does in a conversation. */
  spoken?: boolean
}

/** Sends a message and returns the conversation it is in. Throws an ApiError if it was not accepted. */
export function send({ text, attachments, replaces, usesMemory = true, spoken = false }: Outgoing): Promise<string> {
  turnToModel()
  const { conversation } = useTalk.getState()
  const parent_id = replaces ? replaces.parent_id : (conversation?.messages.at(-1)?.id ?? null)
  const about = { conversation_id: conversation?.id ?? null, uses_memory: conversation?.uses_memory ?? usesMemory }
  return act(() => api.send({ ...about, parent_id, text, attachments, spoken, ...choice() }))
}

/** Writes another version of an answer, with the chosen model or with another one this time. */
export function answerAgain(message: Message, by: Choice = choice()): Promise<string> {
  turnToModel()
  return act(() => api.again(message.id, by))
}

export function showVersion(messageId: string): Promise<string> {
  const { id } = useTalk.getState()
  return act(() => api.showVersion(id!, messageId))
}

/** Stops the answer on screen. What was written so far is kept. */
export async function stopAnswer(): Promise<void> {
  const { live } = useTalk.getState()
  if (!live) return
  changeLive({ stopping: true })
  try {
    await api.stop(live.id)
  } catch (error) {
    noteFailure(codeOf(error))
    changeLive({ stopping: false })
  }
}

/** Resolves once nothing is being written in this conversation any more, or after a few seconds. */
export function untilFree(): Promise<void> {
  return new Promise((resolve) => {
    if (!useTalk.getState().live) return resolve()
    const end = () => {
      window.clearTimeout(timer)
      leave()
      resolve()
    }
    const leave = useTalk.subscribe(({ live }) => live ?? end())
    const timer = window.setTimeout(end, 6000)
  })
}

/** Gives the assistant something to know while it works. It reads it before its next step. */
export async function tellMore(text: string): Promise<void> {
  const { live } = useTalk.getState()
  if (!live) return
  useTalk.setState({ refused: null })
  try {
    const step = await api.tell(live.id, text)
    const now = useTalk.getState().live
    // The news of it may have come faster than the answer to this request.
    if (now?.id === live.id && !now.steps.some((other) => other.id === step.id)) {
      changeLive({ steps: [...now.steps, step] })
    }
  } catch (error) {
    useTalk.setState({ refused: noteFailure(codeOf(error)) })
    throw error
  }
}

/** Lets the assistant rest after the step that goes on, or go on. */
export async function pauseAnswer(rest: boolean): Promise<void> {
  const { live } = useTalk.getState()
  if (!live) return
  try {
    await (rest ? api.pause(live.id) : api.resume(live.id))
    changeLive({ resting: rest })
  } catch (error) {
    noteFailure(codeOf(error))
  }
}

/** Shows what became of something learned here: the memory it is now, or null if it was turned down. */
export function settleLearned(id: string, now: Memory | null) {
  changeMessages((m) =>
    m.learned.some((memory) => memory.id === id)
      ? { ...m, learned: m.learned.flatMap((memory) => (memory.id !== id ? [memory] : now ? [now] : [])) }
      : m,
  )
}

/** Takes back what a message taught. An earlier message here may have said something else, and that counts again. */
export async function unlearn(memoryId: string): Promise<void> {
  const before = await api.unlearn(memoryId)
  settleLearned(memoryId, null)
  const { id } = useTalk.getState()
  if (!before || !id) return
  // It is already taken back, so if this fails, the page is only less complete.
  const now = await api.conversation(id).catch(() => null)
  if (now?.id !== useTalk.getState().id) return
  const learned = new Map(now?.messages.map((m) => [m.id, m.learned]))
  changeMessages((m) => ({ ...m, learned: learned.get(m.id) ?? m.learned }))
}

/** Applies a change made elsewhere, such as a new title from the menu. */
export function adopt(change: Partial<Conversation> & { id: string }) {
  if (useTalk.getState().id === change.id) changeConversation(() => change)
}
