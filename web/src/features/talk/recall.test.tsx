import { act, screen, waitFor, within } from '@testing-library/react'
import type { Message, Recalled } from '../../api/client'
import en from '../../i18n/en'
import { useAssistant } from '../../state/assistant'
import { answer, conversation, failure, json, memory, message, overview, RunStream } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })
const field = () => screen.getByRole('textbox', { name: en.chat.input })

/** Opens a conversation with these messages. */
async function openTalk(messages: Message[], handlers: Parameters<typeof openApp>[1] = {}, values: Parameters<typeof conversation>[1] = {}) {
  const talk = conversation(messages, values)
  const app = openApp(`/c/${talk.id}`, { [`GET conversations/${talk.id}`]: () => json(talk), ...handlers })
  await screen.findByRole('heading', { level: 1, name: talk.title })
  return { ...app, talk }
}

const NOWHERE = { page: null, heading: null, path: null, line: null, start_ms: null, end_ms: null }
const passage = (number: number, values: Partial<Recalled['passages'][number]> = {}): Recalled['passages'][number] => ({
  ...NOWHERE, number, passage_id: 40 + number, source_id: 'd1', source: 'Qoʻllanma.pdf', kind: 'document', origin: 'text',
  page: number, heading: 'Smena', text: `Matn ${number}`, ...values,
})
const learnt = (number: number, text: string, values: Partial<Recalled['notes'][number]> = {}): Recalled['notes'][number] => ({
  ...NOWHERE, number, id: `n${number}`, text, kind: 'fact', quote: null, passage_id: null, source_id: null, source: null, ...values,
})

describe('what an answer was given', () => {
  const question = message({ content: 'Smena qachon?' })
  const reply = answer({
    parent_id: question.id,
    content: 'Soat 8 da [1], juma kuni 9 da [2][3].',
    recalled: {
      memories: [{ id: 'm1', text: 'Ertalab ishlayman.' }],
      passages: [passage(1), passage(2)],
      notes: [
        learnt(2, 'Juma kuni ish 9 da boshlanadi.', { source_id: 'd1', source: 'Qoʻllanma.pdf', quote: 'Matn 2' }),
        learnt(4, 'Dushanba dam olish kuni.'),
      ],
      contradictions: [[2, 4]],
      pages: [],
      withheld: 1,
    },
  })

  it('is said in one line and shown on request', async () => {
    const { user } = await openTalk([question, reply])
    const parts = [en.recall.memories(1), en.recall.passages(2), en.recall.notes(2), en.recall.contradictions(1), en.recall.withheldShort(1)]
    const line = button(parts.join('. '))
    expect(screen.queryByText('Ertalab ishlayman.')).not.toBeInTheDocument()
    await user.click(line)
    expect(line).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('link', { name: 'Ertalab ishlayman.' })).toHaveAttribute('href', '/memory?m=m1')
    expect(screen.getAllByRole('link', { name: 'Qoʻllanma.pdf' })[1]).toHaveAttribute('href', '/learning/sources/d1?p=42')
    expect(screen.getByRole('link', { name: 'Juma kuni ish 9 da boshlanadi.' })).toHaveAttribute('href', '/learning/sources/d1?n=n2')
    expect(screen.getByRole('link', { name: 'Dushanba dam olish kuni.' })).toHaveAttribute('href', '/learning/known?n=n4')
    expect(screen.getByText(en.recall.contradict(2, 4), { exact: false })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: en.recall.settle })).toHaveAttribute('href', '/learning/known')
    expect(screen.getByText('page 2, Smena')).toBeInTheDocument()
    expect(screen.getByText(en.recall.withheld(1))).toBeInTheDocument()
  })

  it('stands behind the numbers in the text, also in later answers', async () => {
    const next = message({ content: 'Juma kuni-chi?', parent_id: reply.id })
    const later = answer({ parent_id: next.id, content: 'Yuqorida aytilganidek [2].' })
    const { user } = await openTalk([question, reply, next, later])
    const [first, last] = screen.getAllByRole('article', { name: en.chat.answer })
    const cited = within(first!).getByRole('button', { name: en.recall.source(1, 'Qoʻllanma.pdf') })
    await user.click(cited)
    expect(screen.getByText('Matn 1')).toBeInTheDocument()
    // The heading is not in the text that is shown, so it is named.
    expect(screen.getByText('page 1, Smena')).toBeInTheDocument()
    await user.click(cited)
    expect(screen.queryByText('Matn 1')).not.toBeInTheDocument()
    // A number that belongs to no source is only a number.
    expect(first).toHaveTextContent('[3]')
    expect(within(first!).queryByRole('button', { name: /Source 3/ })).not.toBeInTheDocument()

    await user.click(within(last!).getByRole('button', { name: en.recall.source(2, 'Qoʻllanma.pdf') }))
    expect(screen.getByText('Matn 2')).toBeInTheDocument()
    // What was learned from the passage stands beside its words.
    expect(screen.getByText('Juma kuni ish 9 da boshlanadi.')).toBeInTheDocument()
  })
})

describe('what was learned', () => {
  const said = 'Men Buxoroga koʻchdim'
  const running = () => {
    const question = message({ content: said })
    const reply = answer({ parent_id: question.id, status: 'running', content: '', finish: null, finished_at: null })
    const run = new RunStream()
    run.first = { type: 'snapshot', message: reply, phase: 'waiting', since: Date.now() }
    return { question, reply, run, handlers: { [`GET runs/${reply.id}/events`]: () => run.connect() } }
  }

  it('is asked for below the answer once that is finished, while the core shows that it learns', async () => {
    const { question, reply, run, handlers } = running()
    const suggested = memory('Men Buxoroda yashayman.', { status: 'suggested', source: 'conversation' })
    const { user, server } = await openTalk([question, reply], {
      ...handlers,
      [`POST memories/${suggested.id}/accept`]: () => json({ ...suggested, status: 'active' }),
      [`DELETE memories/${suggested.id}/learned`]: () => json(null),
    })
    await waitFor(() => expect(run.open).toBe(1))
    act(() => {
      run.send({ type: 'done', message: { ...reply, status: 'complete', content: 'Tabriklayman!' } })
      run.send({ type: 'phase', phase: 'learning', since: Date.now() })
    })
    await waitFor(() => expect(useAssistant.getState().state).toBe('learning'))
    act(() => run.send({ type: 'learned', learned: { [question.id]: [suggested] } }))
    const learned = await screen.findByRole('region', { name: en.memory.suggestions })
    await waitFor(() => expect(useAssistant.getState().state).toBe('idle'))
    await user.click(within(learned).getByRole('button', { name: en.memory.remember }))
    expect(await screen.findByRole('link', { name: suggested.text })).toHaveAttribute('href', `/memory?m=${suggested.id}`)

    await user.click(button(en.memory.forget))
    await waitFor(() => expect(screen.queryByText(suggested.text)).not.toBeInTheDocument())
    expect(server.calls.at(-1)).toMatchObject({ method: 'DELETE', path: `memories/${suggested.id}/learned` })
  })

  it('gives way to what was said earlier when it is taken back', async () => {
    const [first, second] = [message({ content: 'Toshkentda yashayman' }), message({ content: said })]
    const now = memory('Men Buxoroda yashayman.', { source: 'conversation', former: 1, corrected: 'Men Toshkentda yashayman.' })
    const before = { ...now, text: 'Men Toshkentda yashayman.', former: 0, corrected: null }
    const messages = (learned: [Message['learned'], Message['learned']]) => [
      { ...first, learned: learned[0] },
      answer({ id: 'a1', parent_id: first.id, content: 'Yaxshi.' }),
      { ...second, learned: learned[1] },
      answer({ id: 'a2', parent_id: second.id, content: 'Xoʻp.' }),
    ]
    const { user, server, talk } = await openTalk(messages([[], [now]]), { [`DELETE memories/${now.id}/learned`]: () => json(before) })
    expect(screen.getByText(en.memory.instead('Men Toshkentda yashayman.'))).toBeInTheDocument()
    server.on(`GET conversations/${talk.id}`, () => json({ ...talk, messages: messages([[before], []]) }))
    await user.click(button(en.memory.forget))
    expect(await screen.findByRole('link', { name: 'Men Toshkentda yashayman.' })).toBeInTheDocument()
    expect(screen.queryByText('Men Buxoroda yashayman.')).not.toBeInTheDocument()
  })

  it('stays when taking it back fails, and says so', async () => {
    const known = memory('Men Buxoroda yashayman.', { source: 'conversation' })
    const question = message({ content: said, learned: [known] })
    const { user } = await openTalk([question, answer({ parent_id: question.id, content: 'Xoʻp.' })], {
      [`DELETE memories/${known.id}/learned`]: () => failure('changed', 409),
    })
    await user.click(button(en.memory.forget))
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.changed)
    expect(screen.getByText(known.text)).toBeInTheDocument()
  })
})

describe('memory in one conversation', () => {
  const switchName = (state: string) => `${en.recall.switch}: ${state}`

  it('can be left out from the first message on', async () => {
    const { user, server } = openApp('/', { 'POST messages': () => json(conversation([message({ content: 'Sir' })]), 201) })
    await user.click(button(switchName(en.recall.on)))
    await user.click(screen.getByRole('switch', { name: en.recall.switch }))
    expect(button(switchName(en.recall.off))).toHaveTextContent(en.recall.offHere)
    await user.type(field(), 'Sir{Enter}')
    await waitFor(() => expect(server.calls.some((c) => c.path === 'messages')).toBe(true))
    expect(server.calls.find((c) => c.path === 'messages')?.body).toMatchObject({ uses_memory: false })
  })

  it('can be switched later, and the page says when it is off everywhere', async () => {
    const { user, server, talk } = await openTalk([message({ content: 'Salom' })], {
      'GET memories': () => json(overview([], { policy: { learn: 'ask', use: false, lifetime_days: null } })),
    })
    server.on(`PATCH conversations/${talk.id}`, ({ body }) => json({ ...talk, ...(body as object) }))
    await user.click(button(switchName(en.recall.on)))
    expect(await screen.findByText(en.recall.offEverywhere)).toBeInTheDocument()
    await user.click(screen.getByRole('switch', { name: en.recall.switch }))
    expect(await screen.findByRole('button', { name: switchName(en.recall.off) })).toBeInTheDocument()
    expect(server.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ uses_memory: false })
    await user.click(button(en.recall.manage))
    expect(await screen.findByRole('heading', { level: 1, name: en.nav.memory })).toBeInTheDocument()
  })
})
