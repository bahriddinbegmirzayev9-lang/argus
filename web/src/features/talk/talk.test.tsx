import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import type { Attachment, Conversation, Message, ModelOverview } from '../../api/client'
import { MOST_FILES } from '../../chat/drafts'
import { useTalk } from '../../chat/talk'
import en from '../../i18n/en'
import { useAssistant } from '../../state/assistant'
import { useSettings } from '../../state/settings'
import { answer, conversation, failure, json, message, MODELS, RunStream } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

const field = () => screen.getByRole<HTMLTextAreaElement>('textbox', { name: en.chat.input })
const button = (name: string) => screen.getByRole<HTMLButtonElement>('button', { name })
const sent = ({ calls }: ReturnType<typeof openApp>['server'], path = 'messages') =>
  calls.filter((c) => c.method === 'POST' && c.path === path)

/** Opens a conversation with these messages. */
async function openTalk(messages: Message[], handlers: Parameters<typeof openApp>[1] = {}, address = '') {
  const talk = conversation(messages)
  const app = openApp(`/c/${talk.id}${address}`, { [`GET conversations/${talk.id}`]: () => json(talk), ...handlers })
  await screen.findByRole('heading', { level: 1, name: talk.title })
  return { ...app, talk }
}

/** A conversation whose answer is being written. */
function running(content = '') {
  const question = message({ content: 'Salom' })
  const reply = answer({ parent_id: question.id, status: 'running', content, finish: null, finished_at: null })
  const run = new RunStream()
  run.first = { type: 'snapshot', message: reply, phase: 'waiting', since: Date.now() }
  return { question, reply, run, handlers: { [`GET runs/${reply.id}/events`]: () => run.connect() } }
}

describe('a new conversation', () => {
  it('sends the message, shows the answer as it grows and says when it is ready', async () => {
    const { question, reply, run, handlers } = running()
    const talk = conversation([question, reply])
    const { user, path, server } = openApp('/', { 'POST messages': () => json(talk, 201), ...handlers })
    await user.type(field(), 'Salom{Enter}')
    await waitFor(() => expect(path()).toBe(`/c/${talk.id}`))
    // By name, although the user has not chosen one: it must be the model that the page has shown.
    expect(sent(server)[0]?.body).toEqual({
      conversation_id: null, parent_id: null, text: 'Salom', attachments: [], model: 'fake/small', thinking: null, uses_memory: true, spoken: false,
    })
    expect(field()).toHaveValue('')
    expect(await screen.findByText(en.chat.waiting('Small'), { exact: false })).toBeInTheDocument()

    act(() => {
      run.send({ type: 'phase', phase: 'writing', since: Date.now() })
      run.send({ type: 'text', text: '**Va** alaykum' })
    })
    expect((await screen.findByText('Va')).closest('strong')).toBeInTheDocument()
    expect(screen.getByRole('article', { name: en.chat.answer })).toHaveAttribute('aria-busy', 'true')

    act(() => run.send({ type: 'done', message: { ...reply, status: 'complete', content: '**Va** alaykum' } }))
    expect(await screen.findByText(en.chat.ready)).toBeInTheDocument()
    expect(button(en.chat.again)).toBeEnabled()
    expect(useTalk.getState().live).toBeNull()
  })

  it('sends with Enter only when Enter means that', async () => {
    const { user, server } = openApp()
    await user.type(field(), 'a{Shift>}{Enter}{/Shift}b')
    expect(field()).toHaveValue('a\nb')
    // An input method uses Enter to confirm a character.
    fireEvent.keyDown(field(), { key: 'Enter', isComposing: true })
    expect(sent(server)).toHaveLength(0)
    await user.keyboard('{Enter}')
    expect(sent(server)).toHaveLength(1)
  })

  it('lets a touch keyboard start new lines', async () => {
    const usual = window.matchMedia
    vi.stubGlobal('matchMedia', (query: string) => ({ ...usual(query), matches: query.includes('coarse') }))
    const { user, server } = openApp()
    await user.type(field(), 'a{Enter}b')
    expect(field()).toHaveValue('a\nb')
    expect(sent(server)).toHaveLength(0)
    await user.click(button(en.chat.send))
    expect(sent(server)).toHaveLength(1)
  })

  it('keeps the message and says why when it is not accepted', async () => {
    const { user } = openApp('/', { 'POST messages': () => failure('no_models', 503) })
    await user.type(field(), 'Muhim savol{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.no_models)
    expect(field()).toHaveValue('Muhim savol')
    await user.type(field(), '!')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})

describe('while an answer is written', () => {
  it('does not send another message with a file, and says so', async () => {
    const { question, reply, run, handlers } = running('Yarim')
    const { user, server } = await openTalk([question, reply], { ...handlers, 'POST files': () => failure('bad_file') })
    await waitFor(() => expect(run.open).toBe(1))
    fireEvent.paste(field(), { clipboardData: { files: [new File(['x'], 'a.txt')], types: ['Files'] } })
    await user.type(field(), 'Yana{Enter}')
    expect(screen.getByRole('alert')).toHaveTextContent(en.errors.busy)
    expect(field()).toHaveValue('Yana')
    expect(sent(server)).toHaveLength(0)
    expect(sent(server, `runs/${reply.id}/tell`)).toHaveLength(0)
    expect(screen.queryByRole('button', { name: en.chat.edit })).not.toBeInTheDocument()
  })

  it('stops on request and keeps what was written', async () => {
    const { question, reply, run, handlers } = running('Yarim javob')
    const { user, server } = await openTalk([question, reply], {
      ...handlers,
      [`POST runs/${reply.id}/stop`]: () => json(true),
    })
    await waitFor(() => expect(run.open).toBe(1))
    await user.click(button(en.chat.stop))
    expect(sent(server, `runs/${reply.id}/stop`)).toHaveLength(1)
    expect(screen.getByText(en.chat.stopping)).toBeInTheDocument()
    act(() => run.send({ type: 'done', message: { ...reply, status: 'stopped', content: 'Yarim javob' } }))
    // Once on the page and once for people who listen to it.
    await waitFor(() => expect(screen.getAllByText(en.chat.stopped)).toHaveLength(2))
    expect(screen.getByText('Yarim javob')).toBeInTheDocument()
  })

  it('says why it tries again, without telling the reader to do so', async () => {
    const { question, reply, run, handlers } = running()
    run.first = { type: 'snapshot', message: reply, phase: 'retrying', since: Date.now() }
    await openTalk([question, reply], handlers)
    await waitFor(() => expect(run.open).toBe(1))
    act(() => run.send({ type: 'retry', attempt: 2, attempts: 3, delay_ms: 3000, code: 'rate_limited' }))
    expect(await screen.findByText(`${en.chat.setback.rate_limited} ${en.chat.retrying(2, 3)}`)).toBeInTheDocument()
    expect(screen.queryByText(en.errors.rate_limited, { exact: false })).not.toBeInTheDocument()
  })

  it('says when the connection is lost', async () => {
    const { question, reply, run, handlers } = running('Yarim')
    const { server } = await openTalk([question, reply], handlers)
    await waitFor(() => expect(run.open).toBe(1))
    act(() => run.send({ type: 'phase', phase: 'writing', since: Date.now() }))
    await waitFor(() => expect(useAssistant.getState().state).toBe('answering'))
    server.on(`GET runs/${reply.id}/events`, () => Promise.reject(new TypeError('network error')))
    act(() => run.breakOff())
    expect(await screen.findByText(en.chat.lost)).toBeInTheDocument()
    // Nobody knows whether it is still being written, so the core must not say so.
    expect(useAssistant.getState().state).toBe('processing')
    expect(await screen.findByText(en.errors.offline)).toBeInTheDocument()
  })
})

describe('versions', () => {
  const first = message({ content: 'Birinchi savol' })
  const reply = answer({ content: 'Birinchi javob', parent_id: first.id })

  it('edits a question into a new version and moves between them', async () => {
    const edited = message({ content: 'Ikkinchi savol', versions: [] })
    const versions = [first.id, edited.id]
    const second = answer({ content: 'Ikkinchi javob', parent_id: edited.id })
    const { user, server, talk } = await openTalk([first, reply])
    const show = (messages: Message[]) => () => json({ ...talk, messages } satisfies Conversation)
    server.on('POST messages', show([{ ...edited, versions }, second]))
    server.on(`POST conversations/${talk.id}/version`, show([{ ...first, versions }, reply]))

    await user.click(button(en.chat.edit))
    const editor = screen.getByRole('textbox', { name: en.chat.edit })
    expect(editor).toHaveFocus()
    expect(editor).toHaveValue('Birinchi savol')
    await user.clear(editor)
    await user.type(editor, 'Ikkinchi savol{Enter}')
    expect(await screen.findByText('Ikkinchi javob')).toBeInTheDocument()
    expect(sent(server)[0]?.body).toMatchObject({ conversation_id: talk.id, parent_id: null, text: 'Ikkinchi savol' })
    expect(screen.queryByText('Birinchi savol')).not.toBeInTheDocument()

    expect(screen.getByRole('group', { name: en.chat.version(2, 2) })).toBeInTheDocument()
    expect(button(en.chat.newer)).toBeDisabled()
    await user.click(button(en.chat.older))
    expect(await screen.findByText('Birinchi javob')).toBeInTheDocument()
    expect(sent(server, `conversations/${talk.id}/version`)[0]?.body).toEqual({ message_id: first.id })
    expect(screen.getByRole('group', { name: en.chat.version(1, 2) })).toBeInTheDocument()
  })

  it('leaves the editor with Escape and returns to its button', async () => {
    const { user, server } = await openTalk([first, reply])
    await user.click(button(en.chat.edit))
    await user.keyboard(' boshqacha{Escape}')
    expect(screen.queryByRole('textbox', { name: en.chat.edit })).not.toBeInTheDocument()
    await waitFor(() => expect(button(en.chat.edit)).toHaveFocus())
    expect(screen.getByText('Birinchi savol')).toBeInTheDocument()
    expect(sent(server)).toHaveLength(0)
  })

  it('answers again with the chosen model', async () => {
    const { user, server, talk } = await openTalk([first, reply])
    act(() => useSettings.getState().update({ model: 'fake/seeing' }))
    server.on(`POST messages/${reply.id}/again`, () => json(talk))
    await user.click(button(en.chat.again))
    expect(sent(server, `messages/${reply.id}/again`)[0]?.body).toEqual({ model: 'fake/seeing', thinking: null })
  })
})

describe('an answer that failed', () => {
  const question = message({ content: 'Salom' })
  const failed = (error: NonNullable<Message['error']>, values: Partial<Message> = {}) =>
    answer({ parent_id: question.id, status: 'failed', error, finish: null, provider: 'deepseek', model: 'deepseek-flash', ...values })
  const offered = () => screen.queryByRole('button', { name: en.chat.answerWith('Small') })

  it('says why, and offers another try, a local model and the settings', async () => {
    const reply = failed('no_balance')
    const overInternet = { 'GET models': () => json({ ...MODELS, usual: 'fake/seeing' }) }
    const { user, server, talk } = await openTalk([question, reply], overInternet)
    await screen.findByRole('button', { name: `${en.models.choose}: Seeing` })
    expect(screen.getByText(en.errors.no_balance)).toBeInTheDocument()
    expect(button(en.chat.tryAgain)).toBeEnabled()
    expect(screen.getByRole('link', { name: en.models.manage })).toHaveAttribute('href', '/settings#models')
    server.on(`POST messages/${reply.id}/again`, () => json(talk))
    await user.click(offered()!)
    expect(sent(server, `messages/${reply.id}/again`)[0]?.body).toEqual({ model: 'fake/small', thinking: null })
  })

  it('names the model on this computer when it would answer next anyway, instead of offering it twice', async () => {
    const { user, server } = await openTalk([question, failed('no_key')])
    await screen.findByRole('button', { name: `${en.models.choose}: Small` })
    expect(offered()).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: en.chat.tryAgain })).not.toBeInTheDocument()
    server.on('GET models', () => json({ ...MODELS, usual: 'fake/seeing' }))
    act(() => void window.dispatchEvent(new Event('focus')))
    expect(await screen.findByRole('button', { name: en.chat.tryAgain })).toBeEnabled()
    await user.click(offered()!)
    expect(sent(server, `messages/${useTalk.getState().conversation!.messages[1]!.id}/again`)).toHaveLength(1)
  })

  it.each(['interrupted', 'internal', 'filtered'] as const)('does not blame the model for "%s"', async (error) => {
    await openTalk([question, failed(error)])
    expect(screen.getByText(en.errors[error])).toBeInTheDocument()
    expect(button(en.chat.tryAgain)).toBeEnabled()
    expect(offered()).not.toBeInTheDocument()
  })

  it('offers only a model that can do better', async () => {
    const small = MODELS.providers[0]!.models[0]!
    const with_ = (models: Partial<typeof small>[]): ModelOverview => ({
      ...MODELS,
      providers: [{ ...MODELS.providers[0]!, models: models.map((m) => ({ ...small, ...m })) }],
    })
    const { server } = await openTalk([question, failed('no_vision', { provider: 'fake', model: 'small' })])
    expect(screen.queryByRole('button', { name: /^Answer with/ })).not.toBeInTheDocument()
    server.on('GET models', () => json(with_([{}, { id: 'fake/eye', label: 'Eye', vision: true }])))
    await act(() => import('../../state/server').then((s) => s.connect()))
    expect(button(en.chat.answerWith('Eye'))).toBeInTheDocument()
  })

  it('offers nothing below an older answer', async () => {
    const reply = failed('timeout')
    const next = message({ content: 'Yana', parent_id: reply.id })
    await openTalk([question, reply, next, answer({ parent_id: next.id, content: 'Javob' })])
    expect(screen.getByText(en.errors.timeout)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: en.chat.tryAgain })).not.toBeInTheDocument()
  })
})

describe('a search result', () => {
  it('switches to the version that contains the message', async () => {
    const shown = message({ content: 'Yangi' })
    const hidden = message({ content: 'Eski' })
    const { server, talk, router } = await openTalk([shown], {}, `?m=${hidden.id}`)
    // The first request found no handler, so the page has asked for the right version once.
    expect(sent(server, `conversations/${talk.id}/version`)[0]?.body).toEqual({ message_id: hidden.id })
    act(() => useTalk.setState({ conversation: { ...talk, messages: [hidden] } }))
    expect(await screen.findByText('Eski')).toBeInTheDocument()
    await waitFor(() => expect(router.state.location.search).toBe(''))
    expect(screen.getByRole('article', { name: en.chat.you })).toHaveAttribute('data-found', 'true')
  })
})

describe('files', () => {
  const attached = (values: Partial<Attachment> = {}): Attachment => ({
    id: 'f1', name: 'hisob.txt', kind: 'document', media_type: 'text/plain', size: 12, width: null, height: null,
    pages: null, text_chars: 12, text_cut: false, ...values,
  })
  const picture = attached({ id: 'p1', name: 'rasm.png', kind: 'image', media_type: 'image/png', size: 4300, width: 4, height: 3, text_chars: null })
  const input = () => document.querySelector<HTMLInputElement>('input[type="file"]')!
  const file = (name = 'hisob.txt', type = 'text/plain') => new File(['x'], name, { type })

  it('are read, sent with the message, and can be taken out', async () => {
    const question = message({ content: '' })
    const talk = conversation([question])
    const { user, server } = openApp('/', {
      'POST files': () => json(attached(), 201),
      'DELETE files/f1': () => new Response(null, { status: 204 }),
      'POST messages': () => json(talk, 201),
    })
    await user.upload(input(), file())
    expect(await screen.findByText(en.chat.characters('12'))).toBeInTheDocument()
    await user.click(button(en.chat.remove('hisob.txt')))
    expect(screen.queryByText('hisob.txt')).not.toBeInTheDocument()
    expect(server.calls.at(-1)).toMatchObject({ method: 'DELETE', path: 'files/f1' })
    // With nothing to send, there is still something to say.
    expect(button(en.voice.talk)).toBeEnabled()

    await user.upload(input(), file())
    await waitFor(() => expect(button(en.chat.send)).toBeEnabled())
    await user.click(button(en.chat.send))
    expect(sent(server)[0]?.body).toMatchObject({ text: '', attachments: ['f1'] })
  })

  it('that cannot be read say why, and hold the message back', async () => {
    const { user } = openApp('/', { 'POST files': () => failure('file_damaged', 422) })
    await user.type(field(), 'Salom')
    await user.upload(input(), file('x.pdf'))
    expect(await screen.findByText(en.errors.file_damaged)).toBeInTheDocument()
    expect(button(en.chat.send)).toBeDisabled()
    await user.click(button(en.chat.remove('x.pdf')))
    expect(button(en.chat.send)).toBeEnabled()
  })

  it('warn when the model cannot see pictures, until another one is chosen', async () => {
    const { user } = openApp('/', { 'POST files': () => json(picture, 201) })
    await user.upload(input(), file('rasm.png', 'image/png'))
    expect(await screen.findByRole('alert')).toHaveTextContent(en.chat.noVision('Small'))
    expect(button(en.chat.send)).toBeDisabled()
    await user.click(button(`${en.models.choose}: Small`))
    await user.click(screen.getByRole('menuitemradio', { name: /Seeing/ }))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(button(en.chat.send)).toBeEnabled()
  })

  it('can be pasted, but text copied from an office program stays text', async () => {
    const { server } = openApp('/', { 'POST files': () => json(picture, 201) })
    const files = [file('image.png', 'image/png')]
    fireEvent.paste(field(), { clipboardData: { files, types: ['text/plain', 'Files'] } })
    expect(sent(server, 'files')).toHaveLength(0)
    fireEvent.paste(field(), { clipboardData: { files, types: ['Files'] } })
    await waitFor(() => expect(sent(server, 'files')).toHaveLength(1))
  })

  it('can be dropped anywhere on the page, but not folders', async () => {
    const { server } = openApp('/', { 'POST files': () => json(attached(), 201) })
    const item = (name: string, isDirectory: boolean) => ({
      kind: 'file', getAsFile: () => file(name), webkitGetAsEntry: () => ({ isDirectory }),
    })
    const dataTransfer = { types: ['Files'], items: [item('hisob.txt', false), item('papka', true)] }
    fireEvent.dragEnter(document.body, { dataTransfer })
    expect(screen.getByText(en.chat.drop)).toBeInTheDocument()
    fireEvent.drop(document.body, { dataTransfer })
    expect(screen.queryByText(en.chat.drop)).not.toBeInTheDocument()
    expect(await screen.findByRole('alert')).toHaveTextContent(en.chat.folders)
    await waitFor(() => expect(sent(server, 'files')).toHaveLength(1))
    expect(sent(server, 'files')[0]?.headers['x-file-name']).toBe('hisob.txt')
  })

  it('are limited in number, and the page says so', async () => {
    const { user, server } = openApp('/', { 'POST files': () => json(attached(), 201) })
    await user.upload(input(), Array.from({ length: MOST_FILES + 2 }, (_, i) => file(`${i}.txt`)))
    expect(await screen.findByRole('alert')).toHaveTextContent(en.chat.tooMany(MOST_FILES))
    expect(sent(server, 'files')).toHaveLength(MOST_FILES)
  })
})

describe('models', () => {
  it('are chosen by where the conversation goes, and used for the next message', async () => {
    const { user, server } = openApp()
    await user.click(await screen.findByRole('button', { name: `${en.models.choose}: Small` }))
    const local = screen.getByRole('group', { name: en.models.local })
    const remote = screen.getByRole('group', { name: en.models.cloud })
    expect(within(local).getByRole('menuitemradio', { name: /Small/ })).toBeInTheDocument()
    expect(within(remote).getByText(en.models.cloudHint('Fake'))).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: en.models.levels.on }))
    await user.click(within(local).getByRole('menuitemradio', { name: /Small/ }))
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(button(`${en.models.choose}: Small, ${en.models.levelNow.on}`)).toBeInTheDocument()
    await user.type(field(), 'Salom{Enter}')
    expect(sent(server)[0]?.body).toMatchObject({ model: 'fake/small', thinking: 'on' })
  })

  it('are not called missing while the list is still on its way', async () => {
    let arrive: (response: Response) => void = () => {}
    const { user } = openApp('/', { 'GET models': () => new Promise<Response>((done) => (arrive = done)) })
    const unknown = await screen.findByRole('button', { name: `${en.models.choose}: ${en.models.checking}` })
    await user.click(unknown)
    expect(screen.getByRole('menuitemradio', { checked: true })).toHaveTextContent(en.models.checking)
    expect(screen.queryByText(en.models.none)).not.toBeInTheDocument()
    act(() => arrive(json({ usual: null, providers: [] })))
    expect(await screen.findByRole('button', { name: `${en.models.choose}: ${en.models.none}` })).toBeInTheDocument()
  })

  it('are looked up again when the user comes back, for example after adding a key', async () => {
    const { server } = openApp()
    expect(await screen.findByText(en.home.readyLocal('Small'))).toBeInTheDocument()
    server.on('GET models', () => json({ ...MODELS, usual: 'fake/seeing' }))
    act(() => void window.dispatchEvent(new Event('focus')))
    expect(await screen.findByText(en.home.ready('Seeing'))).toBeInTheDocument()
  })

  it('are looked up again when the one on the page is gone, instead of quietly using another', async () => {
    const { user, server } = openApp('/', { 'POST messages': () => failure('no_key', 503) })
    await screen.findByText(en.home.readyLocal('Small'))
    server.on('GET models', () => json({ ...MODELS, usual: 'fake/seeing' }))
    await user.type(field(), 'Maxfiy{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.no_key)
    expect(await screen.findByText(en.home.ready('Seeing'))).toBeInTheDocument()
    expect(sent(server)).toHaveLength(1)
    expect(field()).toHaveValue('Maxfiy')
  })

  it('are looked up again when an answer fails because of them', async () => {
    const { question, reply, run, handlers } = running()
    const { server } = await openTalk([question, reply], handlers)
    await screen.findByRole('button', { name: `${en.models.choose}: Small` })
    await waitFor(() => expect(run.open).toBe(1))
    server.on('GET models', () => json({ ...MODELS, usual: 'fake/seeing' }))
    act(() => run.send({ type: 'done', message: { ...reply, status: 'failed', error: 'unreachable' } }))
    expect(await screen.findByRole('button', { name: `${en.models.choose}: Seeing` })).toBeInTheDocument()
  })

  it('are looked up again after an answer while one of them cannot be reached, because it may be back', async () => {
    const far = { id: 'far', label: 'Far', error: 'unreachable' as const, detail: '', models: [] }
    const { question, reply, run, handlers } = running()
    const { server } = await openTalk([question, reply], {
      ...handlers,
      'GET models': () => json({ ...MODELS, providers: [far, ...MODELS.providers] }),
    })
    await screen.findByRole('button', { name: `${en.models.choose}: Small` })
    await waitFor(() => expect(run.open).toBe(1))
    server.on('GET models', () => json({ ...MODELS, usual: 'fake/seeing' }))
    act(() => run.send({ type: 'done', message: { ...reply, status: 'complete', content: 'Ha' } }))
    expect(await screen.findByRole('button', { name: `${en.models.choose}: Seeing` })).toBeInTheDocument()
  })

  it('say how full the context is, as the provider counted it', async () => {
    const question = message({ content: 'Salom' })
    const reply = answer({ parent_id: question.id, content: 'x', tokens: { input: 19000, output: 2500, reasoning: 500, cached: null, context: 6000 } })
    await openTalk([question, reply])
    expect(await screen.findByRole('button', { name: `${en.chat.context}: ${en.chat.contextOf('6,000', '8,000')}` })).toBeInTheDocument()
  })
})
