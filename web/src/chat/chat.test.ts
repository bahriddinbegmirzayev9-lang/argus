import { waitFor } from '@testing-library/react'
import { ApiError, api, follow, type RunEvent } from '../api/client'
import { useAssistant } from '../state/assistant'
import { nextModel, useServer } from '../state/server'
import { answer, conversation, failure, fakeServer, json, message, MODELS, RunStream } from '../testing/fakeServer'
import { refreshActivity, stopModels, useActivity } from './activity'
import { addFiles, clearDraft, draftOf, MOST_FILES, NEW, removeFile, writeDraft } from './drafts'
import { FlowMeter } from './flow'
import { startPresence } from './presence'
import { answerAgain, open, send, showVersion, stopAnswer, useTalk } from './talk'

const state = () => useAssistant.getState().state
const live = () => useTalk.getState().live

/** A conversation whose answer is being written, on a server that knows it. */
function running(content = '') {
  const question = message({ content: 'Salom' })
  const reply = answer({ parent_id: question.id, status: 'running', content, finish: null, finished_at: null })
  const talk = conversation([question, reply])
  const run = new RunStream()
  run.first = { type: 'snapshot', message: reply, phase: 'waiting', since: 5_000 }
  const server = fakeServer({
    'POST messages': () => json(talk, 201),
    [`GET conversations/${talk.id}`]: () => json(talk),
    [`GET runs/${reply.id}/events`]: () => run.connect(),
    'POST stop': () => json(1),
    [`POST runs/${reply.id}/stop`]: () => json(true),
  })
  return { question, reply, talk, run, server }
}

let disconnect: () => void
beforeEach(() => {
  fakeServer()
  useTalk.setState({ id: null, conversation: null, failed: null, refused: null, live: null })
  useActivity.setState({ runs: [], ready: [] })
  useServer.setState({ online: null, models: null })
  useAssistant.setState({ state: 'idle', detail: null, preview: null, progress: null, resume: null, log: [] })
  disconnect = startPresence()
})
afterEach(async () => {
  disconnect()
  await open(null)
  vi.unstubAllGlobals()
})

describe('requests', () => {
  it('sends the header that other sites cannot send', async () => {
    const { calls } = fakeServer({ 'POST stop': () => json(0) })
    await api.stopAll(true)
    expect(calls[0]).toMatchObject({ method: 'POST', path: 'stop?library=true', headers: { 'x-argus': '1' } })
  })

  it('turns every kind of failure into a code', async () => {
    fakeServer({ 'GET groups': () => failure('busy', 429) })
    await expect(api.groups()).rejects.toMatchObject({ code: 'busy' })
    // What Vite answers while the server is not running.
    fakeServer({ 'GET groups': () => new Response('', { status: 500 }) })
    await expect(api.groups()).rejects.toMatchObject({ code: 'offline' })
    vi.stubGlobal('fetch', () => Promise.reject(new TypeError('Failed to fetch')))
    await expect(api.groups()).rejects.toMatchObject({ code: 'offline' })
  })

  it('reads events that arrive in pieces, also in the middle of a letter', async () => {
    const run = new RunStream()
    fakeServer({ 'GET runs/': () => run.connect() })
    const events: RunEvent[] = []
    const following = follow('a', new AbortController().signal, (event) => events.push(event))
    await waitFor(() => expect(run.open).toBe(1))
    run.sendInPieces({ type: 'text', text: 'Oʻzbekcha, привет 🌙' })
    run.sendInPieces({ type: 'done', message: answer({}) })
    run.close()
    await following
    expect(events.map((e) => e.type)).toEqual(['text', 'done'])
    expect(events[0]).toMatchObject({ text: 'Oʻzbekcha, привет 🌙' })
  })

  it('asks again when a connection is open but silent', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      const run = new RunStream()
      fakeServer({ 'GET runs/': () => run.connect() })
      const leaving = new AbortController()
      const connected: boolean[] = []
      const following = follow('a', leaving.signal, () => undefined, (now) => connected.push(now))
      await vi.advanceTimersByTimeAsync(10_000)
      run.signOfLife()
      await vi.advanceTimersByTimeAsync(10_000)
      expect(run.connections).toBe(1)
      await vi.advanceTimersByTimeAsync(3_000)
      expect(connected).toEqual([true, false, true])
      expect(run).toMatchObject({ connections: 2, open: 1 })
      leaving.abort()
      await following
      expect(run.open).toBe(0)
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('an answer', () => {
  it('is shown while it grows, and moves the assistant through its states', async () => {
    const { talk, reply, run, server } = running()
    const id = await send({ text: 'Salom', attachments: [] })
    expect(id).toBe(talk.id)
    expect(server.calls.at(0)?.body).toEqual({
      uses_memory: true, conversation_id: null, parent_id: null, text: 'Salom', attachments: [], model: null, thinking: null, spoken: false,
    })
    expect(state()).toBe('processing')
    await waitFor(() => expect(run.open).toBe(1))
    run.send({ type: 'phase', phase: 'thinking', since: 6_000 })
    run.send({ type: 'reasoning', text: 'Hm' })
    await waitFor(() => expect(live()?.reasoning).toBe('Hm'))
    expect(state()).toBe('thinking')
    run.send({ type: 'phase', phase: 'writing', since: 9_500 })
    run.send({ type: 'text', text: 'Va alaykum ' })
    run.send({ type: 'text', text: 'assalom' })
    await waitFor(() => expect(live()?.content).toBe('Va alaykum assalom'))
    expect(live()?.reasoningMs).toBe(3_500)
    expect(state()).toBe('answering')
    run.send({ type: 'done', message: { ...reply, status: 'complete', content: 'Va alaykum assalom' } })
    await waitFor(() => expect(live()).toBeNull())
    expect(state()).toBe('idle')
    run.send({ type: 'title', title: 'Salomlashish' })
    run.close()
    await waitFor(() => expect(useTalk.getState().conversation?.title).toBe('Salomlashish'))
    expect(useTalk.getState().conversation?.messages[1]).toMatchObject({ status: 'complete', content: 'Va alaykum assalom' })
  })

  it('reconnects after a broken connection without losing or repeating text', async () => {
    const { talk, reply, run } = running()
    await open(talk.id)
    await waitFor(() => expect(run.open).toBe(1))
    run.send({ type: 'text', text: 'one ' })
    await waitFor(() => expect(live()?.content).toBe('one '))
    run.first = { type: 'snapshot', message: { ...reply, content: 'one two ' }, phase: 'writing', since: 1 }
    run.breakOff()
    await waitFor(() => expect(live()?.connected).toBe(false))
    await waitFor(() => expect(live()).toMatchObject({ connected: true, content: 'one two ' }))
    run.send({ type: 'text', text: 'three' })
    await waitFor(() => expect(live()?.content).toBe('one two three'))
  })

  it('loads the conversation again if the server was restarted meanwhile', async () => {
    const { talk, reply, run, server } = running()
    await open(talk.id)
    await waitFor(() => expect(run.open).toBe(1))
    server.on('GET runs/', () => failure('not_found', 404))
    server.on(`GET runs/${reply.id}/events`, () => failure('not_found', 404))
    const ended = { ...reply, status: 'failed' as const, error: 'interrupted' as const, content: 'one' }
    server.on(`GET conversations/${talk.id}`, () => json({ ...talk, running: false, messages: [talk.messages[0], ended] }))
    run.breakOff()
    await waitFor(() => expect(live()).toBeNull())
    expect(useTalk.getState().conversation?.messages[1]).toMatchObject({ error: 'interrupted', content: 'one' })
    expect(useAssistant.getState()).toMatchObject({ state: 'error', detail: 'interrupted' })
  })

  it('shows the reason when it fails, until the next message', async () => {
    const { reply, run } = running()
    await send({ text: 'Salom', attachments: [] })
    await waitFor(() => expect(run.open).toBe(1))
    run.send({ type: 'done', message: { ...reply, status: 'failed', error: 'no_balance' } })
    await waitFor(() => expect(useAssistant.getState()).toMatchObject({ state: 'error', detail: 'no_balance' }))
    await send({ text: 'Yana', attachments: [] })
    expect(state()).toBe('processing')
  })

  it('stops at once on screen, and keeps its text', async () => {
    const { reply, run, server } = running()
    await send({ text: 'Salom', attachments: [] })
    await waitFor(() => expect(run.open).toBe(1))
    await stopAnswer()
    expect(server.calls.at(-1)?.path).toBe(`runs/${reply.id}/stop`)
    expect(state()).toBe('idle')
    run.send({ type: 'done', message: { ...reply, status: 'stopped', content: 'Yarim' } })
    await waitFor(() => expect(live()).toBeNull())
    expect(state()).toBe('idle')
  })

  it('says when the message was not accepted, and changes nothing', async () => {
    fakeServer({ 'POST messages': () => failure('no_models', 503) })
    const failed = await send({ text: 'Salom', attachments: [] }).catch((e: unknown) => e)
    expect(failed).toBeInstanceOf(ApiError)
    expect(failed).toMatchObject({ code: 'no_models' })
    expect(useTalk.getState().conversation).toBeNull()
    expect(state()).toBe('idle')
  })

  it('goes on in the background when its conversation is left', async () => {
    const { talk, reply, run, server } = running()
    const entry = {
      id: reply.id, conversation_id: talk.id, title: 'Uzoq javob', model: 'fake/small', phase: 'writing', started_at: Date.now(),
    }
    await open(talk.id)
    await waitFor(() => expect(run.open).toBe(1))
    server.on('GET runs', () => json([entry]))
    await open(null)
    await waitFor(() => expect(run.open).toBe(0))
    expect(state()).not.toBe('idle')
    await waitFor(() => expect(state()).toBe('answering'))
    server.on('GET runs', () => json([]))
    await refreshActivity()
    expect(state()).toBe('idle')
    expect(useActivity.getState().ready).toEqual([{ id: talk.id, title: 'Uzoq javob' }])
  })

  it('is not announced later if it was finished on screen', async () => {
    const { talk, reply, run, server } = running()
    server.on('GET runs', () =>
      json([{ id: reply.id, conversation_id: talk.id, title: 'x', model: 'fake/small', phase: 'writing', started_at: Date.now() }]),
    )
    await open(talk.id)
    await waitFor(() => expect(run.open).toBe(1))
    await waitFor(() => expect(useActivity.getState().runs).toHaveLength(1))
    server.on('GET runs', () => json([]))
    run.send({ type: 'done', message: { ...reply, status: 'complete', content: 'Tayyor' } })
    await waitFor(() => expect(live()).toBeNull())
    expect(useActivity.getState().runs).toEqual([])
    await open(null)
    await refreshActivity()
    expect(useActivity.getState().ready).toEqual([])
  })

  it('does not appear on screen if the user has moved on before it was accepted', async () => {
    const { talk, server } = running()
    let accept!: () => void
    server.on('POST messages', () => new Promise((resolve) => (accept = () => resolve(json(talk, 201)))))
    const sending = send({ text: 'Salom', attachments: [] })
    const other = conversation([message({ content: 'x' })])
    server.on(`GET conversations/${other.id}`, () => json(other))
    await open(other.id)
    accept()
    await sending
    expect(useTalk.getState().id).toBe(other.id)
  })
})

describe('versions', () => {
  it('edits, answers again and switches with the right requests', async () => {
    const first = message({ content: 'A' })
    const reply = answer({ parent_id: first.id, content: 'B' })
    const second = message({ content: 'C', parent_id: reply.id })
    const last = answer({ parent_id: second.id, content: 'D' })
    const talk = conversation([first, reply, second, last])
    const { calls } = fakeServer({
      [`GET conversations/${talk.id}`]: () => json(talk),
      'POST messages': () => json(talk, 201),
      [`POST conversations/${talk.id}/version`]: () => json(talk),
    })
    await open(talk.id)
    await send({ text: 'next', attachments: [] })
    expect(calls.at(-1)?.body).toMatchObject({ conversation_id: talk.id, parent_id: last.id })
    await send({ text: 'C2', attachments: [], replaces: second })
    expect(calls.at(-1)?.body).toMatchObject({ conversation_id: talk.id, parent_id: reply.id, text: 'C2' })
    await send({ text: 'A2', attachments: [], replaces: first })
    expect(calls.at(-1)?.body).toMatchObject({ conversation_id: talk.id, parent_id: null })
    await answerAgain(last)
    expect(calls.at(-1)).toMatchObject({ path: `messages/${last.id}/again`, body: { model: null, thinking: null } })
    await showVersion(reply.id)
    expect(calls.at(-1)?.body).toEqual({ message_id: reply.id })
  })
})

describe('the assistant and the microphone', () => {
  it('returns to the answer when listening ends', async () => {
    const { run } = running()
    await send({ text: 'Salom', attachments: [] })
    await waitFor(() => expect(run.open).toBe(1))
    const { dispatch } = useAssistant.getState()
    dispatch({ type: 'REQUEST_PERMISSION', detail: 'mic_permission' })
    dispatch({ type: 'LISTEN', detail: 'mic_on' })
    run.send({ type: 'phase', phase: 'writing', since: 1 })
    await waitFor(() => expect(live()?.phase).toBe('writing'))
    expect(state()).toBe('listening')
    dispatch({ type: 'STOP' })
    expect(state()).toBe('answering')
  })

  it('stays quiet after stopping everything', async () => {
    const { reply, run, server } = running()
    await send({ text: 'Salom', attachments: [] })
    await waitFor(() => expect(run.open).toBe(1))
    server.on('GET runs', () =>
      json([{ id: reply.id, conversation_id: 'x', title: '', model: '', phase: 'writing', started_at: 1 }]),
    )
    await stopModels(true)
    useAssistant.getState().dispatch({ type: 'STOP' })
    await refreshActivity()
    expect(state()).toBe('idle')
    expect(server.calls.some((c) => c.path === 'stop?library=true')).toBe(true)
  })
})

describe('drafts', () => {
  afterEach(() => clearDraft(NEW))

  it('keeps text and files for each conversation', async () => {
    const attachment = { id: 'f', name: 'a.txt', kind: 'document', media_type: 'text/plain', size: 1, width: null, height: null, pages: null, text_chars: 1, text_cut: false }
    const { calls } = fakeServer({ 'POST files': () => json(attachment, 201), 'DELETE files/f': () => new Response(null, { status: 204 }) })
    writeDraft(NEW, 'Yarim gap')
    expect(addFiles(NEW, [new File(['x'], 'ҳисобот.txt')])).toBe(0)
    expect(draftOf(NEW).files[0]).toMatchObject({ name: 'ҳисобот.txt', attachment: null, error: null })
    await waitFor(() => expect(draftOf(NEW).files[0]?.attachment).toEqual(attachment))
    expect(calls[0]?.headers['x-file-name']).toBe(encodeURIComponent('ҳисобот.txt'))
    expect(sessionStorage.getItem('zehn.drafts')).toContain('Yarim gap')
    expect(draftOf('other').text).toBe('')
    removeFile(NEW, draftOf(NEW).files[0]!)
    expect(calls.at(-1)).toMatchObject({ method: 'DELETE', path: 'files/f' })
    expect(draftOf(NEW).files).toEqual([])
  })

  it('explains files that cannot be used, and does not take too many', async () => {
    fakeServer({ 'POST files': () => failure('file_locked', 422) })
    const files = Array.from({ length: MOST_FILES + 2 }, (_, i) => new File(['x'], `${i}.pdf`))
    expect(addFiles(NEW, files)).toBe(2)
    await waitFor(() => expect(draftOf(NEW).files.every((f) => f.error === 'file_locked')).toBe(true))
    clearDraft(NEW)
    const large = new File(['x'], 'large.pdf')
    Object.defineProperty(large, 'size', { value: 40 * 1024 * 1024 })
    addFiles(NEW, [large])
    expect(draftOf(NEW).files[0]?.error).toBe('file_too_large')
  })
})

describe('models', () => {
  it('never replaces a chosen model that is gone by another one', () => {
    expect(nextModel(MODELS, null)?.id).toBe('fake/small')
    expect(nextModel(MODELS, 'fake/seeing')?.id).toBe('fake/seeing')
    // Otherwise a private conversation could go to a server on the internet without anyone noticing.
    expect(nextModel(MODELS, 'local/gone')).toBeNull()
  })
})

describe('the speed of the text', () => {
  it('rises with the text and fades by itself', () => {
    const meter = new FlowMeter()
    for (let t = 0; t < 1000; t += 33) meter.add(8, t)
    const steady = meter.read(1000).level
    expect(steady).toBeGreaterThan(0.4)
    expect(steady).toBeLessThan(0.95)
    expect(meter.read(1400).level).toBeLessThan(steady / 1.5)
    expect(meter.read(4000).level).toBeLessThan(0.01)
  })
})
