import { api, codeOf, type ErrorCode, type Heard, type Message } from '../api/client'
import { muteMicrophone, showMicrophone, startMicrophone, stopMicrophone } from '../audio/microphone'
import { stopTestSound } from '../audio/testSound'
import { say } from '../app/ui'
import { stopAnswer, useTalk } from '../chat/talk'
import { DICTIONARIES, errorText } from '../i18n'
import { useAssistant } from '../state/assistant'
import { useSettings, type Language } from '../state/settings'
import { saidElsewhere } from '../state/face'
import { useSaying, useVoice, voices, type VoiceMode } from '../state/voice'
import { hold, isSounding, lower, saidLately, Speech, stopSpeaking, wakeVoice } from './speaker'
import { Speakable } from './speakable'
import { PAUSES, Turns } from './turns'
import { afterName, isEcho, languageOf, orderIn } from './words'

/**
 * Talking with Argus. The microphone is on from `startVoice` to `endVoice`, and only then. The sound goes to the
 * server on this computer, which writes it down and forgets it.
 */

/** The message field on the page. What is said goes there. */
export interface Field {
  /** Adds to what stands in the field. */
  write: (text: string) => void
  /** Sends it. Fails if it was not accepted. */
  send: (text: string) => Promise<void>
}

/** So long, no name is needed after it was spoken with. (ms) */
const STAYS_TURNED = 25_000
/** Nobody has to think of turning the microphone off. (ms) */
const SLEEPS: Record<Exclude<VoiceMode, 'off'>, number> = { dictate: 12_000, try: 30_000, talk: 5 * 60_000 }
/** With so many letters, the language of an answer can be told. */
const ENOUGH = 40

let field: Field | null = null
/** The user wants to talk, and is on the way to a page with a message field. */
let awaited = false
/** Raised with every start and end, so that late answers do not count. */
let session = 0
let turns = new Turns()
/** What was said in this turn so far. */
let parts: string[] = []
/** Argus was speaking when this turn began. */
let during = false
/** When what is being said began. */
let spokeFrom = 0
let turnedUntil = 0
let sleeping = 0
/** What was said is written down in the order in which it was said. */
let writing: Promise<void> = Promise.resolve()

const words = () => DICTIONARIES[useSettings.getState().language]

/** Tells where the message field is. Returns how to take it away again. Without it, nobody could answer. */
export function setField(now: Field): () => void {
  field = now
  // Not at once: the page may still be moving things to their places.
  if (awaited) window.setTimeout(() => awaited && field && void startVoice('talk'))
  return () => {
    if (field !== now) return
    field = null
    const { mode } = useVoice.getState()
    if (mode === 'talk' || mode === 'dictate') endVoice()
  }
}

/** Begins or ends a conversation, from wherever the user is. */
export function toggleTalking(goHome: () => void) {
  if (useVoice.getState().mode !== 'off') return endVoice()
  if (field) return void startVoice('talk')
  awaited = true
  goHome()
}

export function spokenLanguage(): Language | null {
  const { spoken, language } = useSettings.getState()
  return spoken === 'any' ? null : (spoken ?? language)
}

export async function startVoice(mode: Exclude<VoiceMode, 'off'>): Promise<void> {
  endVoice()
  awaited = false
  stopTestSound()
  stopSpeaking()
  const mine = ++session
  turns = new Turns(PAUSES[useSettings.getState().pause])
  parts = []
  during = false
  turnedUntil = 0
  useVoice.setState({ ...useVoice.getInitialState(), mode, phase: 'opening' })
  // Both take a moment. Whoever speaks meanwhile is heard as well.
  const ready = api.hear(new Int16Array(0), spokenLanguage()).then(() => null, codeOf)
  if (mode === 'talk') void voices.load().then(wakeVoice)
  const on = await startMicrophone(hear)
  if (mine !== session) return
  if (!on) {
    useVoice.setState(useVoice.getInitialState())
    return
  }
  sleepLater()
  const trouble = await ready
  if (mine !== session) return
  if (trouble) return fail(trouble)
  if (useVoice.getState().phase === 'opening') useVoice.setState({ phase: 'waiting' })
}

export function endVoice() {
  if (useVoice.getState().mode === 'off') return
  session++
  window.clearTimeout(sleeping)
  stopMicrophone()
  stopSpeaking()
  useVoice.setState(useVoice.getInitialState())
  const { state, detail, dispatch } = useAssistant.getState()
  if (detail === 'mic_permission') dispatch({ type: 'DENY' })
  else if (state === 'listening' || state === 'processing') dispatch({ type: 'FINISH' })
}

function fail(trouble: ErrorCode) {
  endVoice()
  useAssistant.getState().dispatch({ type: 'FAIL', detail: trouble })
}

export function mute(muted: boolean) {
  if (useVoice.getState().mode === 'off') return
  muteMicrophone(muted)
  turns.forget()
  useVoice.setState({ muted, phase: 'waiting' })
  hold(false)
  lower(false)
  const { state, dispatch } = useAssistant.getState()
  if (muted && state === 'listening') dispatch({ type: 'FINISH' })
  settle()
}

function sleepLater() {
  window.clearTimeout(sleeping)
  const { mode } = useVoice.getState()
  // Whoever wants to call it by its name wants to do so at any time.
  if (mode === 'off' || (mode === 'talk' && useSettings.getState().byName)) return
  sleeping = window.setTimeout(() => {
    if (useTalk.getState().live || isSounding()) return sleepLater()
    endVoice()
    if (mode === 'talk') say(words().voice.asleep)
  }, SLEEPS[mode])
}

/** Every 20 ms of sound comes through here. */
function hear(piece: Int16Array) {
  const { mode, muted } = useVoice.getState()
  if (mode === 'off' || muted) return
  const sounding = isSounding()
  if (sounding && !turns.speaking && !useSettings.getState().interrupting) return turns.forget()
  const event = turns.hear(piece, sounding)
  switch (event?.type) {
    case 'began':
      during = sounding
      spokeFrom = Date.now()
      window.clearTimeout(sleeping)
      useVoice.setState({ phase: 'hearing', ignored: null })
      // First it only becomes quieter. Often it was nothing.
      if (during) lower(true)
      break
    case 'sure':
      if (during) hold(true)
      break
    case 'nothing':
      goOn()
      break
    case 'said': {
      const { sound, over } = event
      const [mine, meanwhile] = [session, during]
      if (over) {
        useVoice.setState({ phase: 'writing' })
        if (mode === 'talk' && !meanwhile) useAssistant.getState().dispatch({ type: 'INPUT' })
      }
      writing = writing.then(() => (mine === session ? writeDown(sound, over, meanwhile, mine) : undefined))
      break
    }
  }
}

async function writeDown(sound: Int16Array<ArrayBuffer>, over: boolean, meanwhile: boolean, mine: number) {
  let heard: Heard
  try {
    heard = await api.hear(sound, spokenLanguage())
  } catch (error) {
    if (mine === session) fail(codeOf(error))
    return
  }
  if (mine !== session) return
  if (heard.text) parts.push(heard.text)
  if (!over) return
  const text = parts.join(' ')
  parts = []
  if (!text || (meanwhile && isEcho(text, saidLately()))) {
    useVoice.setState({ ignored: meanwhile ? null : 'nothing' })
    return goOn()
  }
  await understand(text, heard.ms)
}

/** It was nothing. Whatever was going on goes on. */
function goOn() {
  lower(false)
  hold(false)
  useVoice.setState({ phase: turns.speaking ? 'hearing' : 'waiting' })
  sleepLater()
  const { state, dispatch } = useAssistant.getState()
  if (state === 'processing' && !useTalk.getState().live) dispatch({ type: 'FINISH' })
  settle()
}

async function understand(text: string, took: number) {
  const { mode } = useVoice.getState()
  if (mode !== 'talk') {
    useVoice.setState({ heard: text, took })
    if (mode === 'dictate') field?.write(text)
    return goOn()
  }
  if (saidElsewhere(spokeFrom)) {
    useVoice.setState({ ignored: 'away', heard: null })
    return goOn()
  }
  let meant = text
  if (useSettings.getState().byName && Date.now() > turnedUntil) {
    const rest = afterName(text)
    // It was said to somebody else. It is not shown, sent or kept.
    if (rest === null) {
      useVoice.setState({ ignored: 'name', heard: null })
      return goOn()
    }
    meant = rest
  }
  turnedUntil = Date.now() + STAYS_TURNED
  const order = orderIn(meant)
  if (order || !meant) {
    leaveUnsaid()
    if (order === 'goodbye') return endVoice()
    if (order === 'stop' && useTalk.getState().live) void stopAnswer()
    return goOn()
  }
  useVoice.setState({ heard: meant, took })
  leaveUnsaid()
  try {
    await field?.send(meant)
  } catch {
    // Why is shown above the field, and what was said stands in it.
    if (!useTalk.getState().live) field?.write(meant)
  }
  goOn()
}

/** Whenever nothing else is going on in a conversation by voice, it listens. */
function settle() {
  const { mode, muted, phase } = useVoice.getState()
  if (mode === 'off' || muted || phase === 'writing' || phase === 'opening') return
  const { state, dispatch } = useAssistant.getState()
  if (state !== 'idle' && state !== 'learning') return
  if (dispatch({ type: 'LISTEN', detail: 'mic_on' })) showMicrophone()
}

/** The answer that is being said, or was. */
let telling: { id: string; speech: Speech | null; text: Speakable | null; asked: Set<string> } | null = null

/** The rest of this answer is not said any more. */
function leaveUnsaid() {
  if (telling) telling.speech = null
  stopSpeaking()
  lower(false)
}

const instead = (language: Language) => DICTIONARIES[language].voice.instead

function tell(id: string, content: string, live: boolean) {
  if (!telling?.speech || telling.id !== id) return
  if (!telling.text) {
    if (live && content.length < ENOUGH) return
    const { language } = useSettings.getState()
    const found = languageOf(content, language)
    telling.text = new Speakable(found, instead(found))
    telling.speech.speak(found)
  }
  const fresh = telling.text.next(content, live)
  if (fresh.length > 0) telling.speech.add(fresh)
}

function tellAnswers(now: ReturnType<typeof useTalk.getState>, before: ReturnType<typeof useTalk.getState>) {
  if (now.id !== before.id && before.id !== null && telling) leaveUnsaid()
  const { live } = now
  if (live) {
    const aloud = useVoice.getState().mode === 'talk' || useSettings.getState().aloud
    if (!aloud) return
    if (telling?.id !== live.id) {
      const speech = new Speech(live.id, useSettings.getState().language, told)
      telling = { id: live.id, speech, text: null, asked: new Set() }
    }
    if (live.stopping) return leaveUnsaid()
    tell(live.id, live.content, true)
    const asking = live.steps.find((step) => step.status === 'asking')
    if (asking && !telling?.asked.has(asking.id)) {
      telling?.asked.add(asking.id)
      telling?.speech?.add([words().voice.asks])
    }
    return
  }
  if (!before.live || telling?.id !== before.live.id || !telling.speech) return
  const answer = now.conversation?.messages.find((message) => message.id === telling?.id)
  if (!answer || answer.status === 'stopped') return leaveUnsaid()
  if (answer.status === 'failed') telling.speech.add([errorText(words(), answer.error ?? 'internal')])
  else tell(answer.id, answer.content, false)
  telling.speech.finish()
}

function told(trouble: ErrorCode | null) {
  if (trouble) say(errorText(words(), trouble))
  if (turnedUntil > 0) turnedUntil = Date.now() + STAYS_TURNED
  sleepLater()
  settle()
}

/** Reads an answer out, or stops reading it. */
export function readAloud(message: Pick<Message, 'id' | 'content'>) {
  if (useSaying.getState().about === message.id) return leaveUnsaid()
  sayText(message.id, message.content, languageOf(message.content, useSettings.getState().language))
}

export function sayText(about: string, text: string, language: Language) {
  leaveUnsaid()
  const speech = new Speech(about, language, told)
  speech.add(new Speakable(language, instead(language)).next(text, false))
  speech.finish()
}

/** Connects the voice with the conversation. Returns a function that ends it. */
export function startTalking(): () => void {
  const stop = [
    useTalk.subscribe(tellAnswers),
    useAssistant.subscribe((now, before) => {
      if (now.state !== before.state && (now.state === 'idle' || now.state === 'learning')) settle()
    }),
    useSettings.subscribe((now, before) => {
      if (now.pause !== before.pause) turns.waitFor(PAUSES[now.pause])
    }),
  ]
  return () => {
    stop.forEach((end) => end())
    endVoice()
    stopSpeaking()
  }
}
