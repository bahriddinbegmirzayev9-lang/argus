import { act, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { Heard } from '../api/client'
import { useTalk } from '../chat/talk'
import { useAssistant } from '../state/assistant'
import { useSettings } from '../state/settings'
import { useVoice } from '../state/voice'
import { answer, conversation, failure, json, message, RunStream } from '../testing/fakeServer'
import { forgetEverything, openApp } from '../testing/openApp'

/** What the microphone would hand over. The real one needs a browser. */
const mic = vi.hoisted(() => ({ hear: null as ((piece: Int16Array) => void) | null, muted: false, refuses: false }))
vi.mock('../audio/microphone', async (original) => ({
  ...(await original<object>()),
  startMicrophone: async (hear: (piece: Int16Array) => void) => {
    const { dispatch } = useAssistant.getState()
    if (mic.refuses) return dispatch({ type: 'FAIL', detail: 'mic_denied' }) && false
    mic.hear = hear
    return dispatch({ type: 'LISTEN', detail: 'mic_on' })
  },
  stopMicrophone: () => void (mic.hear = null),
  muteMicrophone: (muted: boolean) => void (mic.muted = muted),
  showMicrophone: () => undefined,
}))

/** Sentences that are being heard now. Each ends when the test says so. */
let sounding: { text: string; end: () => void }[] = []
class FakeContext {
  currentTime = 0
  destination = {}
  state = 'running'
  createGain = () => ({ gain: { value: 1, setTargetAtTime: () => undefined }, connect: () => undefined })
  createAnalyser = () => ({
    connect: () => undefined, fftSize: 1024, frequencyBinCount: 512, context: { sampleRate: 48_000 },
    getFloatTimeDomainData: () => undefined, getByteFrequencyData: () => undefined,
  })
  decodeAudioData = async (data: ArrayBuffer) => new TextDecoder().decode(data)
  createBufferSource = () => {
    const source = {
      buffer: '',
      onended: null as (() => void) | null,
      connect: () => undefined,
      start: () => void sounding.push({ text: source.buffer, end: () => source.stop() }),
      stop: () => {
        sounding = sounding.filter((one) => one.text !== source.buffer)
        source.onended?.()
      },
    }
    return source
  }
  resume = async () => undefined
  suspend = async () => undefined
  close = async () => undefined
}

/** What the server understands, one after another. */
let understood: string[] = []
const handlers = {
  'POST voice/hear': ({ body }: { body: unknown }) =>
    json({ text: (body as Int16Array).length > 0 ? (understood.shift() ?? '') : '', language: 'en', ms: 600 } satisfies Heard),
  'POST voice/say': ({ body }: { body: unknown }) => new Response((body as { text: string }).text),
}

const PIECE = 320
const loud = Int16Array.from({ length: PIECE }, (_, i) => Math.round(9000 * Math.sin(i * 0.7)))
const quiet = Int16Array.from({ length: PIECE }, (_, i) => Math.round(20 * Math.sin(i * 0.7)))
const pieces = (piece: Int16Array, ms: number) => {
  for (let i = 0; i < ms / 20; i++) mic.hear?.(piece)
}
/** Somebody says something and makes a pause. */
async function speak(text: string) {
  understood.push(text)
  await act(async () => {
    pieces(quiet, 200)
    pieces(loud, 700)
    pieces(quiet, 1000)
    await new Promise((done) => setTimeout(done, 30))
  })
}

type Server = ReturnType<typeof openApp>['server']
const sent = (server: Server, what: string) =>
  server.calls.filter((one) => `${one.method} ${one.path}`.startsWith(what)).map((one) => one.body)

beforeEach(() => {
  forgetEverything()
  understood = []
  sounding = []
  Object.assign(mic, { hear: null, muted: false, refuses: false })
  vi.stubGlobal('AudioContext', FakeContext)
})
afterEach(() => vi.unstubAllGlobals())

const status = () => within(screen.getByRole('group', { name: 'Conversation' })).getByRole('status').textContent

test('what is dictated is written into the field and not sent', async () => {
  const { server, user } = openApp('/', handlers)
  await user.click(await screen.findByRole('button', { name: 'Speak instead of typing' }))
  expect(await screen.findByRole('button', { name: /^Microphone on/ })).toBeInTheDocument()
  await speak('Buy bread')
  await speak('and milk.')
  expect(screen.getByRole('textbox', { name: 'Message' })).toHaveValue('Buy bread and milk.')
  expect(sent(server, 'POST messages')).toHaveLength(0)
  // The sound goes to the server on this computer with the language that the user speaks.
  expect(sent(server, 'POST voice/hear').length).toBe(3)
  await user.click(screen.getByRole('button', { name: 'Stop dictating' }))
  expect(mic.hear).toBeNull()
  expect(useVoice.getState().mode).toBe('off')
  expect(useAssistant.getState().state).toBe('idle')
})

test('with its name wanted, everything else is forgotten', async () => {
  useSettings.getState().update({ byName: true })
  const { server, user } = openApp('/', { ...handlers, 'POST messages': () => failure('internal', 500) })
  await user.click(await screen.findByRole('button', { name: 'Talk with Argus' }))
  await speak('I will tell you a secret')
  expect(sent(server, 'POST messages')).toHaveLength(0)
  expect(useVoice.getState()).toMatchObject({ heard: null, ignored: 'name' })
  expect(status()).toMatch(/Begin with “Argus”/)
  await speak('Argus, what time is it?')
  expect(sent(server, 'POST messages')[0]).toMatchObject({ text: 'What time is it?' })
  // It was not accepted, so nothing of it is lost.
  expect(screen.getByRole('textbox', { name: 'Message' })).toHaveValue('What time is it?')
})

test('the microphone is off as soon as its sign is pressed, or the page is left', async () => {
  const { user, router } = openApp('/', handlers)
  await user.click(await screen.findByRole('button', { name: 'Talk with Argus' }))
  await user.click(await screen.findByRole('button', { name: /^Microphone on/ }))
  expect(mic.hear).toBeNull()
  await user.click(await screen.findByRole('button', { name: 'Talk with Argus' }))
  await user.click(screen.getByRole('button', { name: 'Mute the microphone' }))
  expect(mic.muted).toBe(true)
  await speak('Nobody hears this')
  expect(status()).toBe('The microphone is muted')
  expect(useTalk.getState().id).toBeNull()
  await act(() => router.navigate('/memory'))
  await waitFor(() => expect(useVoice.getState().mode).toBe('off'))
  expect(mic.hear).toBeNull()
})

test('without a model for the language, or without permission, it says so and turns off', async () => {
  const { user } = openApp('/voice', {
    ...handlers,
    'POST voice/hear': () => failure('no_speech_model', 422),
  })
  await user.click(await screen.findByRole('button', { name: 'Try it' }))
  expect(await screen.findByText(/no model on this computer that understands speech/)).toBeInTheDocument()
  expect(mic.hear).toBeNull()
  mic.refuses = true
  await user.click(screen.getByRole('button', { name: 'Try it' }))
  expect(await screen.findByText(/browser blocked the microphone/)).toBeInTheDocument()
})

test('the page for the voice shows what was understood, and lets every language be heard', async () => {
  const { server, user } = openApp('/voice', handlers)
  expect(await screen.findByText('uz-small')).toBeInTheDocument()
  expect(screen.getByText('No model on this computer')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Try it' }))
  await speak('One two three')
  expect(await screen.findByText('One two three')).toBeInTheDocument()
  expect(screen.getByText('Written down in 0.6 s')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Stop' }))
  await user.click(screen.getByRole('button', { name: 'Listen: Oʻzbekcha' }))
  await waitFor(() => expect(sounding).toHaveLength(1))
  expect(sent(server, 'POST voice/say')[0]).toMatchObject({ voice: 'simple/uz', speed: 1 })
  expect(screen.getByRole('button', { name: 'Listen: Русский' })).toBeDisabled()
})

test('in a conversation, what is said is sent, and the answer is said sentence by sentence', async () => {
  // What the test before has played could still be heard in the room.
  await new Promise((done) => setTimeout(done, 400))
  const stream = new RunStream()
  const question = message({ content: 'What is pi?' })
  const reply = answer({ parent_id: question.id, status: 'running', finish: null, finished_at: null })
  const begun = conversation([question, reply], { running: true })
  const { server, user } = openApp('/', {
    ...handlers,
    'POST messages': () => json(begun),
    [`GET conversations/${begun.id}`]: () => json(begun),
    [`GET runs/${reply.id}/events`]: () => stream.connect(),
  })
  await user.click(await screen.findByRole('button', { name: 'Talk with Argus' }))
  await waitFor(() => expect(status()).toBe('Listening'))
  await speak('What is pi?')
  expect(sent(server, 'POST messages')[0]).toMatchObject({ text: 'What is pi?', spoken: true })
  await act(async () => {
    stream.send({ type: 'snapshot', message: reply, phase: 'writing', since: Date.now() })
    stream.send({ type: 'text', text: 'Pi is the ratio of a circle to its diameter. It is about ' })
    await new Promise((done) => setTimeout(done, 80))
  })
  expect(sounding.map((one) => one.text)).toEqual(['Pi is the ratio of a circle to its diameter.'])
  expect(useAssistant.getState().state).toBe('speaking')
  expect(status()).toBe('Speak to interrupt')
  const whole = 'Pi is the ratio of a circle to its diameter. It is about 3.14.'
  await act(async () => {
    stream.send({ type: 'done', message: { ...reply, status: 'complete', finish: 'stop', content: whole, finished_at: Date.now() } })
    await new Promise((done) => setTimeout(done, 50))
    sounding[0]!.end()
    await new Promise((done) => setTimeout(done, 50))
  })
  expect(sounding.map((one) => one.text)).toEqual(['It is about 3.14.'])
  await act(async () => {
    sounding[0]!.end()
    await new Promise((done) => setTimeout(done, 20))
  })
  // And it listens again.
  expect(useAssistant.getState().state).toBe('listening')
  expect(mic.hear).not.toBeNull()

  // Reading it again can be interrupted. Its own voice is no interruption.
  await user.click(screen.getByRole('button', { name: 'Read aloud' }))
  await waitFor(() => expect(sounding).toHaveLength(1))
  await act(async () => pieces(quiet, 600))
  await speak('pie is the ratio of a circle')
  expect(sounding).toHaveLength(1)
  await speak('stop')
  expect(sounding).toHaveLength(0)
  expect(useVoice.getState().mode).toBe('talk')
  await speak('Goodbye!')
  expect(useVoice.getState().mode).toBe('off')
  expect(sent(server, 'POST messages')).toHaveLength(1)
})
