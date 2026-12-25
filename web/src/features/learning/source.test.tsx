import { act, screen, waitFor, within } from '@testing-library/react'
import type { ActiveWork, Note, Source, SourceText } from '../../api/client'
import en from '../../i18n/en'
import { stopWatching, watchWork } from '../../state/learning'
import { json, learnedOf, MODELS, note, noteCount, passage, quizOf, sourceOf, work } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => {
  stopWatching()
  vi.unstubAllGlobals()
})

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })

const BOOK = sourceOf('Fizika.pdf', { id: 'book', media_type: 'application/pdf', pages: 2, studied: 3, kept_chars: 100_000, used_count: 2 })
const PASSAGES = [
  passage(1, '# Suv\n\nSuv **100** gradusda qaynaydi. ', { page: 1, heading: 'Suv' }),
  passage(2, 'Muz 0 gradusda eriydi.\n', { page: 1, heading: 'Suv' }),
  passage(3, 'Bugʻ koʻzga koʻrinmaydi.', { page: 2, heading: 'Bugʻ' }),
]
const BOILING = note('Suv 100 °C da qaynaydi.', {
  id: 'boiling', source_id: 'book', passage_id: 1, page: 1, heading: 'Suv', quote: 'Suv **100** gradusda qaynaydi.', status: 'draft',
})
const MELTING = note('Muz 0 gradusda eriydi.', {
  id: 'melting', source_id: 'book', passage_id: 2, page: 1, heading: 'Suv', quote: 'Muz 0 gradusda eriydi.', status: 'draft', kind: 'definition',
})
const VAPOUR = note('Bugʻ — koʻrinmas gaz.', { id: 'vapour', source_id: 'book', passage_id: 3, page: 2, quote: 'Bugʻ koʻzga koʻrinmaydi.', agree: 2 })

/** The page of one source, with a server that keeps what is changed. */
async function openSource(values: Partial<Source> = {}, kept: Note[] = [], handlers: Parameters<typeof openApp>[1] = {}, search = '') {
  let source = { ...BOOK, ...values }
  let notes = kept
  const text = (): SourceText => ({ source, passages: PASSAGES.slice(0, source.passages), pictures: [] })
  const app = openApp(`/learning/sources/book${search}`, {
    'GET sources': () => json([source]),
    'GET sources/book': () => json(text()),
    'GET learned': () => json(learnedOf([{ id: 'topic', name: 'Suv' }])),
    'GET notes': () => json(notes),
    'POST notes/approve': ({ body }) => {
      const { ids } = body as { ids: string[] }
      notes = notes.map((one) => (ids.includes(one.id) ? { ...one, status: 'approved' } : one))
      return json(ids.length)
    },
    'POST notes/delete': ({ body }) => {
      const { ids } = body as { ids: string[] }
      notes = notes.filter((one) => !ids.includes(one.id))
      return json(ids.length)
    },
    'PATCH notes/': ({ path, body }) => {
      const id = path.split('/')[1]
      notes = notes.map((one) => (one.id === id ? { ...one, ...(body as object), edited: true } : one))
      return json(notes.find((one) => one.id === id))
    },
    ...handlers,
  })
  await screen.findByRole('heading', { level: 1, name: source.name })
  const sent = () => app.server.calls.filter((call) => call.method !== 'GET').map(({ method, path, body }) => ({ method, path, body }))
  return { ...app, sent, change: (next: Partial<Source>) => void (source = { ...source, ...next }) }
}

const learned = () => screen.getByRole('region', { name: en.learning.learnedFrom })
const reader = () => screen.getByRole('region', { name: en.learning.says })
const marked = () => [...reader().querySelectorAll('mark')].map((mark) => mark.textContent).join('')
/** The button that opens a statement. */
const said = (text: string) => within(learned()).getByRole('button', { name: new RegExp(`^${text}`) })

describe('a source', () => {
  it('shows what it is, what it says, and that Argus may use it', async () => {
    await openSource()
    const head = screen.getByRole('heading', { level: 1 }).closest('header')!
    expect(head).toHaveTextContent(`PDF, 2 pages, 2 KB, ${en.learning.used(2)}`)
    expect(within(head).getByRole('switch')).toBeChecked()
    await waitFor(() => expect(reader()).toHaveTextContent(/Page 1.*Suv 100 gradusda qaynaydi. Muz 0 gradusda eriydi.*Page 2.*Bugʻ/))
    expect(within(reader()).getByRole('heading', { name: 'Suv' })).toBeInTheDocument()
    expect(within(learned()).getByText(en.learning.nothingWorth)).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: en.learning.gaps })).not.toBeInTheDocument()
  })

  it('shows the words that a statement rests on beside it', async () => {
    const { user, router } = await openSource({}, [VAPOUR, { ...BOILING, status: 'approved' }])
    await waitFor(() => expect(said('Bugʻ')).toHaveTextContent(`Fact, page 2, ${en.learning.agree(2)}`))
    expect(marked()).toBe('')
    await user.click(said('Suv 100'))
    await waitFor(() => expect(marked()).toBe('Suv 100 gradusda qaynaydi.'))
    expect(router.state.location.search).toBe('?n=boiling')
    await user.click(said('Bugʻ'))
    await waitFor(() => expect(marked()).toBe('Bugʻ koʻzga koʻrinmaydi.'))
    expect(said('Suv 100')).toHaveAttribute('aria-expanded', 'false')
    await user.click(said('Bugʻ'))
    await waitFor(() => expect(marked()).toBe(''))
  })

  it('opens at the passage that an answer used', async () => {
    await openSource({}, [], {}, '?p=3')
    await waitFor(() => expect(reader().querySelector('[data-wanted]')).toHaveTextContent('Bugʻ koʻzga koʻrinmaydi.'))
  })

  it('has every suggestion wait for the user', async () => {
    const { user, sent } = await openSource({}, [BOILING, MELTING, { ...VAPOUR, status: 'draft' }])
    const waiting = await screen.findByRole('region', { name: en.learning.waiting })
    expect(waiting).toHaveTextContent(en.learning.waitingHint)
    await user.click(within(waiting).getByRole('button', { name: `${en.learning.refuse}: ${VAPOUR.text}` }))
    await waitFor(() => expect(waiting).not.toHaveTextContent(VAPOUR.text))
    await user.click(within(waiting).getByRole('button', { name: `${en.learning.approve}: ${MELTING.text}` }))
    await waitFor(() => expect(waiting).not.toHaveTextContent(MELTING.text))
    // With only one left, there is no need for a button for all.
    expect(within(waiting).queryByRole('button', { name: en.learning.approveAll(1) })).not.toBeInTheDocument()
    expect(sent()).toEqual([
      { method: 'POST', path: 'notes/delete', body: { ids: ['vapour'] } },
      { method: 'POST', path: 'notes/approve', body: { ids: ['melting'] } },
    ])
    expect(said('Muz 0')).toHaveTextContent('Definition, page 1')
  })

  it('has all of them approved at once', async () => {
    const { user, sent } = await openSource({}, [BOILING, MELTING])
    await user.click(await screen.findByRole('button', { name: en.learning.approveAll(2) }))
    expect(await screen.findByText(en.learning.approved(2))).toBeInTheDocument()
    expect(sent()[0]!.body).toEqual({ ids: ['boiling', 'melting'] })
    expect(screen.queryByRole('region', { name: en.learning.waiting })).not.toBeInTheDocument()
  })

  it('lets a suggestion be put into better words, which approves it', async () => {
    const { user, sent } = await openSource({}, [BOILING])
    await user.click(await screen.findByRole('button', { name: /^Suv 100 °C/ }))
    await user.click(button(en.chat.edit))
    const field = within(learned()).getByRole('textbox', { name: en.learning.statement })
    await user.clear(field)
    await user.type(field, 'Dengiz sathida suv 100 °C da qaynaydi.')
    await user.click(within(learned()).getByRole('button', { name: en.learning.approve }))
    await waitFor(() => expect(said('Dengiz sathida')).toHaveTextContent(en.learning.edited))
    expect(sent()).toEqual([
      { method: 'PATCH', path: 'notes/boiling', body: { text: 'Dengiz sathida suv 100 °C da qaynaydi.', kind: 'fact', topic_id: 'topic', status: 'approved' } },
    ])
  })

  it('can be wrong: then the words of the user count', async () => {
    const own = note('Togʻda suv pastroq haroratda qaynaydi.', { id: 'own', kind: 'correction' })
    const { user, sent, router } = await openSource({}, [{ ...BOILING, status: 'approved' }], {
      'POST notes': () => json(own, 201),
      'GET notes/own': () => json(own),
    })
    await user.click(await screen.findByRole('button', { name: /^Suv 100 °C/ }))
    await user.click(button(en.learning.wrongSource))
    const dialog = screen.getByRole('dialog', { name: en.learning.correctTitle })
    expect(dialog).toHaveTextContent(en.learning.corrects(BOILING.text))
    expect(within(dialog).getByRole('button', { name: en.learning.add })).toBeDisabled()
    await user.type(within(dialog).getByRole('textbox', { name: en.learning.statement }), own.text)
    await user.click(within(dialog).getByRole('button', { name: en.learning.add }))
    expect(await screen.findByText(en.learning.corrected)).toBeInTheDocument()
    expect(sent()).toEqual([
      {
        method: 'POST', path: 'notes',
        body: { text: own.text, kind: 'correction', quote: null, topic_id: 'topic', topic: null, subject_id: null, corrects: 'boiling', local_only: false },
      },
    ])
    await user.click(button(en.recall.show))
    expect(router.state.location).toMatchObject({ pathname: '/learning/known', search: '?t=topic&n=own' })
  })

  it('no longer says something: the user keeps it in their own words, or deletes it', async () => {
    const { user, sent } = await openSource({}, [{ ...VAPOUR, outdated: true, passage_id: null, page: null }], { 'POST notes': () => json(VAPOUR, 201) })
    const group = await screen.findByRole('region', { name: en.learning.outdatedGroup })
    await user.click(within(group).getByRole('button', { name: /^Bugʻ/ }))
    // There is no place left to show, and nothing to edit about the source.
    expect(screen.queryByRole('button', { name: en.chat.edit })).not.toBeInTheDocument()
    await user.click(button(en.learning.keepOwn))
    const dialog = screen.getByRole('dialog', { name: en.learning.keepOwn })
    expect(within(dialog).getByRole('textbox', { name: en.learning.statement })).toHaveValue(VAPOUR.text)
    await user.click(within(dialog).getByRole('button', { name: en.learning.add }))
    await waitFor(() => expect(sent().at(-1)?.body).toMatchObject({ text: VAPOUR.text, kind: 'fact', corrects: 'vapour' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: en.learning.keepOwn })).not.toBeInTheDocument())
    await user.click(within(group).getByRole('button', { name: en.learning.remove }))
    await user.click(within(screen.getByRole('dialog', { name: en.learning.removeNoteTitle })).getByRole('button', { name: en.learning.remove }))
    await waitFor(() => expect(group).not.toBeInTheDocument())
    expect(screen.getByText(en.learning.removed)).toBeInTheDocument()
  })

  it('says what Argus does not know of it', async () => {
    await openSource({
      text_chars: 400_000,
      gaps: [
        { what: 'page', why: 'no_text', count: 4, ranges: [[4, 6], [9, 9]], names: [] },
        { what: 'file', why: 'binary', count: 5, ranges: [], names: ['a.png', 'b.png', 'c.png', 'd.png'] },
      ],
    })
    const gaps = (await screen.findByRole('heading', { name: en.learning.gaps })).closest('section')!
    expect(within(gaps).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      '4 pages (4–6, 9): nothing readable there',
      '5 files or pages (a.png, b.png, c.png, …): not text',
      en.learning.cut(25),
    ])
    expect(screen.getByRole('heading', { name: en.learning.steps.read }).closest('li')).toHaveTextContent(en.learning.readPartly)
  })

  it('is missing if there is none', async () => {
    openApp('/learning/sources/nothing', { 'GET sources': () => json([BOOK]) })
    expect(await screen.findByRole('heading', { level: 1, name: en.errors.not_found })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: en.learning.back })).toHaveAttribute('href', '/learning')
  })
})

describe('how far Argus has come', () => {
  const step = (name: string) => screen.getByRole('heading', { level: 3, name }).closest('li')!

  it('studies the rest, shows how it goes on, and can be stopped', async () => {
    const studying = work({ task: 'study', state: 'running', stage: 'studying', progress: 0.5, since: 3_000 })
    let works: ActiveWork[] = []
    const { user, change, sent } = await openSource({ studied: 1 }, [], {
      'POST sources/book/study': () => {
        works = [{ source_id: 'book', work: studying }]
        change({ study: studying })
        return json({ ...BOOK, study: studying })
      },
      'POST sources/book/stop': () => json(BOOK),
      'GET work': () => json(works),
    })
    expect(step(en.learning.steps.studied)).toHaveTextContent(en.learning.share(33))
    // Two thirds of 100,000 letters. The small model runs on this computer, so nothing has to be paid.
    expect(step(en.learning.steps.studied)).toHaveTextContent(en.learning.localWorker)
    await user.click(button(en.learning.studyRest))
    await waitFor(() => expect(step(en.learning.steps.studied)).toHaveTextContent(`${en.learning.stages.studying}, 50%`))
    expect(sent()).toEqual([{ method: 'POST', path: 'sources/book/study', body: { model: 'fake/small', language: 'en', all: false } }])
    await user.click(within(step(en.learning.steps.studied)).getByRole('button', { name: en.shell.stop }))
    expect(sent().at(-1)).toMatchObject({ path: 'sources/book/stop' })
    works = []
    change({ studied: 3, study: work({ task: 'study', since: 3_000 }), notes: noteCount({ draft: 1 }) })
    await act(watchWork)
    await waitFor(() => expect(step(en.learning.steps.studied)).toHaveTextContent(en.learning.readAll))
    expect(button(en.learning.studyAgain)).toBeInTheDocument()
  })

  it('says what studying costs with a model over the internet', async () => {
    const cloud = { ...MODELS, usual: 'fake/seeing' }
    await openSource({ studied: 0 }, [], { 'GET models': () => json(cloud) })
    await waitFor(() => expect(step(en.learning.steps.studied)).toHaveTextContent(en.learning.studyCost('Seeing', '40K')))
    expect(within(learned()).getByText(en.learning.beforeStudy)).toBeInTheDocument()
  })

  it('does not study something private without a model on this computer', async () => {
    const cloud = { ...MODELS, usual: 'fake/seeing', providers: MODELS.providers.map((one) => ({ ...one, models: one.models.filter((model) => !model.local) })) }
    await openSource({ studied: 0, local_only: true }, [], { 'GET models': () => json(cloud) })
    await waitFor(() => expect(step(en.learning.steps.studied)).toHaveTextContent(en.learning.noWorker))
    expect(button(en.learning.studyNow)).toBeDisabled()
  })

  it('shows how well it is known, and the tests about it', async () => {
    const quiz = quizOf('Fizika.pdf', [], { id: 'quiz', source_id: 'book', items: 6, zehn: { right: 5, asked: 6, at: 1_000 } })
    const { user } = await openSource({ check: { right: 5, asked: 6, at: 1_000 } }, [], { 'GET quizzes': () => json([quiz]) })
    expect(step(en.learning.steps.tested)).toHaveTextContent(en.learning.score(5, 6))
    const link = await screen.findByRole('link', { name: en.learning.tests.questions(6) })
    expect(link).toHaveAttribute('href', '/learning/tests/quiz')
    expect(link.closest('li')).toHaveTextContent(`You: ${en.learning.tests.untaken}Argus: 5 of 6`)
    await user.click(button(en.learning.test))
    expect(screen.getByRole('combobox', { name: en.learning.tests.about })).toHaveDisplayValue('Fizika.pdf')
  })
})
