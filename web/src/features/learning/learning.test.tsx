import { act, screen, waitFor, within } from '@testing-library/react'
import type { ActiveWork, LibrarySearch, Source, SourceText } from '../../api/client'
import en from '../../i18n/en'
import { stopWatching, tell, useLearning, watchWork } from '../../state/learning'
import { abilitiesWith, failure, json, learnedOf, MODELS, note, noteCount, sourceOf, work } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'
import { isAddress, lessonsIn } from './understand'

beforeEach(forgetEverything)
afterEach(() => {
  stopWatching()
  vi.unstubAllGlobals()
})

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })
const none = () => new Response(null, { status: 204 })

const BOOK = sourceOf('Fizika.pdf', {
  id: 'book', media_type: 'application/pdf', pages: 120, subject_id: 'subject', studied: 3,
  notes: noteCount({ approved: 4, draft: 2 }), check: { right: 5, asked: 6, at: 1_000 },
})
const OWN = sourceOf('Choy damlash', { id: 'own', kind: 'explanation', local_only: true, original: false })
const TOPIC = { id: 'heat', name: 'Issiqlik', notes: noteCount({ approved: 4, draft: 2 }), source_ids: ['book'] }

/** The library, with a server that keeps what is changed. */
async function openLibrary(kept: Source[], handlers: Parameters<typeof openApp>[1] = {}, address = '/learning') {
  let state = kept
  const idOf = (path: string) => path.split(/[/?]/)[1]!
  const set = (id: string, change: (source: Source) => Source | null) => {
    state = state.flatMap((source) => (source.id === id ? (change(source) ?? []) : source))
    return json(state.find((source) => source.id === id))
  }
  const app = openApp(address, {
    'GET sources': () => json(state),
    'GET sources/book': () => json({ source: BOOK, passages: [], pictures: [] } satisfies SourceText),
    'GET learned': () => json(learnedOf([TOPIC])),
    'PATCH sources/': ({ path, body }) => set(idOf(path), (source) => ({ ...source, ...(body as object) })),
    'DELETE sources/': ({ path }) => (set(idOf(path), () => null), none()),
    ...handlers,
  })
  await screen.findByRole('navigation', { name: en.nav.learning })
  const change = (next: Source[]) => void (state = next)
  /** What was sent, except for questions. */
  const sent = () => app.server.calls.filter((call) => call.method !== 'GET').map(({ method, path, body }) => ({ method, path, body }))
  return { ...app, change, sent }
}

const row = async (name: string) => (await screen.findByRole('link', { name })).closest('li')!

describe('the library', () => {
  it('stands by subject, with what Argus knows of each', async () => {
    await openLibrary([OWN, BOOK])
    const book = await row('Fizika.pdf')
    expect(book).toHaveTextContent('PDF, 120 pages, 2 KB')
    expect(book).toHaveTextContent(`6 statements, 2 waiting for you, ${en.learning.score(5, 6)}`)
    expect(within(book).getByRole('link')).toHaveAttribute('href', '/learning/sources/book')
    const own = await row('Choy damlash')
    expect(own).toHaveTextContent(`Your explanation, ${en.learning.onlyHere}`)
    expect(own).toHaveTextContent(en.learning.unstudied)
    expect(screen.getAllByRole('heading', { level: 2 }).map((heading) => heading.textContent)).toEqual([
      'Fizika', en.learning.withoutSubject, en.learning.canRead,
    ])
    expect(screen.getByRole('link', { name: /^Sources ?2$/ })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: /^Knowledge ?6$/ })).toBeInTheDocument()
  })

  it('says what is missing in a source, and what went wrong the last time', async () => {
    await openLibrary([
      { ...BOOK, gaps: [{ what: 'page', why: 'no_text', count: 3, ranges: [[4, 6]], names: [] }] },
      { ...OWN, study: work({ task: 'study', state: 'failed', error: 'no_models' }) },
    ])
    expect(await row('Fizika.pdf')).toHaveTextContent(`${en.learning.readPartly}. 6 statements`)
    expect(await row('Choy damlash')).toHaveTextContent(`${en.learning.notStudied} ${en.errors.no_models}`)
  })

  it('never counts what could not be read as known', async () => {
    const locked = sourceOf('Sirli.pdf', { id: 'locked', read_at: null, reading: work({ state: 'failed', error: 'file_locked' }) })
    const { user, sent } = await openLibrary([locked], {
      'GET learned': () => json(learnedOf([])),
      'POST sources/locked/read': () => json({ ...locked, reading: work({ state: 'waiting' }) }),
    })
    const trouble = (await screen.findByRole('heading', { name: en.learning.trouble })).closest('section')!
    expect(trouble).toHaveTextContent(`Sirli.pdf${en.errors.file_locked}`)
    expect(screen.queryByRole('link', { name: 'Sirli.pdf' })).not.toBeInTheDocument()
    // It is not among the sources, neither in number nor in the search.
    expect(screen.getByRole('link', { name: en.learning.parts.library })).toBeInTheDocument()
    expect(screen.queryByRole('searchbox')).not.toBeInTheDocument()
    await user.click(within(trouble).getByRole('button', { name: en.learning.tryAgain }))
    await user.click(within(trouble).getByRole('button', { name: `${en.learning.remove}: Sirli.pdf` }))
    await waitFor(() => expect(trouble).not.toBeInTheDocument())
    expect(sent().map(({ method, path }) => `${method} ${path}`)).toEqual(['POST sources/locked/read', 'DELETE sources/locked'])
    expect(screen.getByText(en.learning.empty)).toBeInTheDocument()
  })

  it('takes a source out of the answers', async () => {
    const { user, sent } = await openLibrary([BOOK])
    await user.click(await screen.findByRole('switch', { name: en.learning.inAnswers('Fizika.pdf') }))
    await waitFor(() => expect(screen.getByRole('switch', { name: en.learning.inAnswers('Fizika.pdf') })).not.toBeChecked())
    expect(sent()).toEqual([{ method: 'PATCH', path: 'sources/book', body: { enabled: false } }])
  })

  it('does everything with a source from its menu, and deletes it only after asking', async () => {
    const { user, sent } = await openLibrary([BOOK], {
      'POST subjects': () => json({ ...learnedOf([TOPIC]), subjects: [...learnedOf([TOPIC]).subjects, { id: 'new', name: 'Kimyo', topics: [] }] }),
    })
    const choose = async (name: string) => {
      await user.click(await screen.findByRole('button', { name: `${en.history.actions}: Fizika.pdf` }))
      await user.click(screen.getByRole('button', { name }))
    }
    await choose(en.learning.rename)
    const name = screen.getByRole('textbox', { name: en.learning.name })
    await user.clear(name)
    await user.type(name, 'Fizika, 9-sinf{Enter}')
    await waitFor(() => expect(sent().at(-1)?.body).toEqual({ name: 'Fizika, 9-sinf' }))
    await screen.findByRole('link', { name: 'Fizika, 9-sinf' })

    await user.click(button(`${en.history.actions}: Fizika, 9-sinf`))
    await user.click(button(en.learning.subject))
    await user.selectOptions(screen.getByRole('combobox', { name: en.learning.subject }), en.learning.newSubject)
    await user.type(screen.getByRole('textbox', { name: en.learning.newSubject }), 'Kimyo')
    await user.click(button(en.history.save))
    await waitFor(() => expect(sent().at(-1)?.body).toEqual({ subject_id: 'new' }))

    await user.click(button(`${en.history.actions}: Fizika, 9-sinf`))
    expect(screen.getByRole('link', { name: en.learning.original })).toHaveAttribute('href', '/api/sources/book/original')
    await user.click(button(en.learning.allowLocal))
    await waitFor(() => expect(sent().at(-1)?.body).toEqual({ local_only: true }))

    await user.click(button(`${en.history.actions}: Fizika, 9-sinf`))
    await user.click(button(en.learning.remove))
    const asked = screen.getByRole('dialog', { name: en.learning.removeTitle })
    expect(asked).toHaveTextContent(en.learning.removeText('Fizika, 9-sinf'))
    expect(sent().at(-1)?.method).toBe('PATCH')
    await user.click(within(asked).getByRole('button', { name: en.learning.remove }))
    await waitFor(() => expect(screen.queryByRole('link', { name: 'Fizika, 9-sinf' })).not.toBeInTheDocument())
    expect(sent().at(-1)).toMatchObject({ method: 'DELETE', path: 'sources/book' })
  })

  it('finds words in what was learned and in the texts', async () => {
    const hits = Array.from({ length: 7 }, (_, i) => ({
      note: note(`Suv ${i}`, { id: `n${i}`, source_id: i === 0 ? null : 'book' }),
      fragments: [{ text: 'Suv', hit: true }, { text: ` ${i}`, hit: false }],
    }))
    const found: LibrarySearch = {
      notes: hits,
      by_meaning: false,
      sources: [
        {
          source_id: 'book',
          name: [{ text: 'Fizika.pdf', hit: false }],
          hits: [
            {
              passage_id: 42, page: 7, heading: 'Qaynash', path: null, line: null, start_ms: null, end_ms: null, by_meaning: false,
              fragments: [{ text: '…', hit: false }, { text: 'suv', hit: true }, { text: ' qaynaydi', hit: false }],
            },
          ],
        },
      ],
    }
    const { user, server } = await openLibrary([BOOK], {
      'GET sources/search': ({ path }) => json(path.endsWith('q=suv') ? found : { ...found, notes: [], sources: [] }),
    })
    const search = await screen.findByRole('searchbox', { name: en.learning.search })
    await user.type(search, 'suv')
    const learned = await screen.findByRole('link', { name: /^Suv 0/ })
    expect(within(learned).getByText('Suv').tagName).toBe('MARK')
    // The user's own words are not in any source.
    expect(learned).toHaveAttribute('href', '/learning/known?n=n0')
    expect(screen.getByRole('link', { name: /^Suv 1/ })).toHaveAttribute('href', '/learning/sources/book?n=n1')
    expect(screen.queryByRole('link', { name: /^Suv 6/ })).not.toBeInTheDocument()
    await user.click(button(en.history.more))
    expect(screen.getByRole('link', { name: /^Suv 6/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /suv qaynaydi/ })).toHaveAttribute('href', '/learning/sources/book?p=42')
    expect(screen.getByText('page 7, Qaynash')).toBeInTheDocument()

    await user.clear(search)
    await user.type(search, 'xyz')
    expect(await screen.findByText(en.learning.nothing('xyz'))).toBeInTheDocument()
    await user.clear(search)
    expect(await screen.findByRole('link', { name: 'Fizika.pdf' })).toBeInTheDocument()
    expect(server.calls.filter((call) => call.path.startsWith('sources/search')).length).toBeLessThanOrEqual(6)
  })

  it('shows how far the reading is, and says elsewhere when something is ready', async () => {
    const reading = { ...BOOK, read_at: null, notes: noteCount(), studied: 0, check: null, reading: work({ state: 'running', stage: 'looking', progress: 0.456 }) }
    let works: ActiveWork[] = [{ source_id: 'book', work: reading.reading }]
    const { user, router, change, sent } = await openLibrary([reading], {
      'GET work': () => json(works),
      'POST sources/book/stop': () => json(reading),
    })
    const now = (await screen.findByRole('heading', { name: en.learning.now })).closest('section')!
    expect(now).toHaveTextContent(`Fizika.pdf${en.learning.stages.looking}, 45%`)
    // What is being read is neither known nor in trouble.
    expect(screen.queryByRole('heading', { name: en.learning.trouble })).not.toBeInTheDocument()
    await user.click(within(now).getByRole('button', { name: en.learning.stopWork('Fizika.pdf') }))
    expect(sent()).toEqual([{ method: 'POST', path: 'sources/book/stop', body: undefined }])

    await act(() => router.navigate('/memory'))
    // The library fades out first.
    await waitFor(() => expect(screen.queryByRole('navigation', { name: en.nav.learning })).not.toBeInTheDocument())
    works = []
    change([BOOK])
    await act(watchWork)
    const news = await screen.findByRole('link', { name: en.learning.news.read('Fizika.pdf') })
    expect(news).toHaveAttribute('href', '/learning/sources/book')
    await user.click(news)
    expect(await screen.findByRole('heading', { level: 1, name: 'Fizika.pdf' })).toBeInTheDocument()
    expect(useLearning.getState().news).toEqual([])
  })

  it('does not announce what can be seen there anyway', async () => {
    await openLibrary([BOOK])
    act(() => tell({ id: 'book', what: 'studied', name: 'Fizika.pdf' }))
    await waitFor(() => expect(useLearning.getState().news).toEqual([]))
    // A test stands on another page.
    act(() => tell({ id: 'quiz', what: 'quiz', name: 'Fizika.pdf' }))
    expect(await screen.findByRole('link', { name: en.learning.news.quiz('Fizika.pdf') })).toHaveAttribute('href', '/learning/tests/quiz')
  })
})

describe('teaching', () => {
  const field = () => screen.getByRole<HTMLTextAreaElement>('textbox', { name: en.learning.teach })
  const everyModel = () => button(new RegExp(`^${en.learning.everyModel}`))
  const ownModels = () => button(new RegExp(`^${en.learning.localModels}`))
  const pick = (user: ReturnType<typeof openApp>['user'], ...files: File[]) =>
    user.upload(screen.getByLabelText(en.learning.chooseFiles, { selector: 'input' }), files)
  const wishes = (path: string) => Object.fromEntries(new URLSearchParams(path.split('?')[1]))

  it('asks how something is to be learned before anything is sent', async () => {
    const page = sourceOf('Python docs', { id: 'page', kind: 'page', address: 'https://docs.python.org/3', read_at: null, reading: work({ state: 'waiting' }) })
    const { user, change, sent } = await openLibrary([], {
      'POST sources/link': () => (change([page]), json(page, 201)),
      'GET work': () => json([{ source_id: 'page', work: page.reading }]),
    })
    expect(button(en.learning.add)).toBeDisabled()
    // Pressing Enter once too often decides nothing.
    await user.type(field(), 'docs.python.org/3{Enter}')
    await user.keyboard('{Enter}')
    const dialog = screen.getByRole('dialog', { name: en.learning.newLinks(1) })
    expect(dialog).toHaveTextContent('docs.python.org/3')
    expect(sent()).toEqual([])
    await user.tab()
    expect(within(dialog).getByRole('switch', { name: en.learning.study })).toHaveFocus()
    await user.click(within(dialog).getByRole('switch', { name: en.learning.follow }))
    // Closing it is an answer too: nothing is sent, and what was typed stays.
    await user.click(within(dialog).getByRole('button', { name: en.shell.close }))
    expect(field()).toHaveValue('docs.python.org/3')
    expect(sent()).toEqual([])

    await user.click(button(en.learning.add))
    await user.click(screen.getByRole('switch', { name: en.learning.follow }))
    await user.click(everyModel())
    await waitFor(() => expect(sent()).toHaveLength(1))
    expect(sent()[0]).toEqual({
      method: 'POST',
      path: 'sources/link',
      body: { address: 'docs.python.org/3', local_only: false, look: true, follow: true, spoken: null, study: true, model: 'fake/small', language: 'en' },
    })
    expect(screen.queryByRole('dialog', { name: en.learning.newLinks(1) })).not.toBeInTheDocument()
    expect(field()).toHaveValue('')
    const now = (await screen.findByRole('heading', { name: en.learning.now })).closest('section')!
    await waitFor(() => expect(now).toHaveTextContent(`Python docs${en.learning.stages.waiting}`))
  })

  it('asks of a video what matters for it, and nothing else', async () => {
    const { user, sent } = await openLibrary([], { 'POST sources/link': () => json(sourceOf('Fotosintez', { kind: 'video' }), 201) })
    await user.type(field(), 'https://youtu.be/1X1DWAmbOKQ')
    await user.click(button(en.learning.add))
    const dialog = screen.getByRole('dialog', { name: en.learning.newLinks(1) })
    expect(within(dialog).queryByRole('switch', { name: en.learning.follow })).not.toBeInTheDocument()
    expect(dialog).toHaveTextContent(en.learning.lookVideoHint)
    expect(dialog).toHaveTextContent(en.learning.videoNote)
    await user.selectOptions(within(dialog).getByRole('combobox', { name: en.learning.spoken }), 'uz')
    await user.click(everyModel())
    await waitFor(() => expect(sent()).toHaveLength(1))
    expect(sent()[0]!.body).toMatchObject({ look: true, follow: false, spoken: 'uz' })
  })

  it('says beforehand that nobody here can write down what is said', async () => {
    const { user } = await openLibrary([], {
      'GET abilities': () => json(abilitiesWith({ speech: [], speech_now: { uz: null, ru: null, en: null } })),
    })
    await pick(user, new File(['…'], 'maʼruza.mp3', { type: 'audio/mpeg' }))
    const dialog = screen.getByRole('dialog', { name: en.learning.newFiles(1) })
    await waitFor(() => expect(dialog).toHaveTextContent(en.learning.deaf))
    expect(within(dialog).queryByRole('combobox', { name: en.learning.spoken })).not.toBeInTheDocument()
    // There is nothing to see in a recording of sound.
    expect(within(dialog).queryByRole('switch', { name: en.learning.look })).not.toBeInTheDocument()
  })

  it('gives an explanation a name, and keeps private what is only for this computer', async () => {
    const { user, sent } = await openLibrary([], { 'POST sources/text': () => json(OWN, 201) })
    await user.type(field(), 'Ohm qonuni.{Shift>}{Enter}{/Shift}U = I · R{Enter}')
    const dialog = screen.getByRole('dialog', { name: en.learning.newText })
    const name = within(dialog).getByRole('textbox', { name: en.learning.name })
    expect(name).toHaveValue('Ohm qonuni')
    expect(ownModels()).toHaveTextContent(en.learning.localWorker)
    await user.clear(name)
    await user.type(name, 'Om qonuni')
    await user.click(within(dialog).getByRole('switch', { name: en.learning.study }))
    await user.click(ownModels())
    await waitFor(() => expect(sent()).toHaveLength(1))
    expect(sent()[0]).toMatchObject({
      path: 'sources/text',
      body: { name: 'Om qonuni', text: 'Ohm qonuni.\nU = I · R', local_only: true, study: false, follow: false },
    })
  })

  it('hands over files one after the other, and says which was refused and why', async () => {
    const { user, change, sent } = await openLibrary([], {
      'POST sources/file': ({ body }) => {
        if ((body as File).name !== 'a.md') return failure('file_unsupported')
        change([BOOK])
        return json(BOOK, 201)
      },
    })
    await pick(user, new File(['# A'], 'a.md', { type: 'text/markdown' }), new File(['?'], 'b.xyz'))
    const dialog = screen.getByRole('dialog', { name: en.learning.newFiles(2) })
    expect(dialog).toHaveTextContent('a.mdb.xyz')
    await user.click(within(dialog).getByRole('switch', { name: en.learning.look }))
    await user.click(everyModel())
    const trouble = (await screen.findByRole('heading', { name: en.learning.trouble })).closest('section')!
    expect(trouble).toHaveTextContent(`b.xyz${en.errors.file_unsupported}`)
    expect(sent().map(({ path, body }) => [(body as File).name, wishes(path)])).toEqual([
      ['a.md', { local_only: 'false', look: 'false', follow: 'false', study: 'true', model: 'fake/small', language: 'en' }],
      ['b.xyz', { local_only: 'false', look: 'false', follow: 'false', study: 'true', model: 'fake/small', language: 'en' }],
    ])
    expect(await screen.findByRole('link', { name: 'Fizika.pdf' })).toBeInTheDocument()
    await user.click(within(trouble).getByRole('button', { name: `${en.shell.close}: b.xyz` }))
    expect(trouble).not.toBeInTheDocument()
  })

  it('does not promise to read a picture that no model can see', async () => {
    const { user, sent } = await openLibrary([], { 'POST sources/file': () => json(BOOK, 201) })
    await pick(user, new File(['png'], 'sxema.png', { type: 'image/png' }))
    // The only model that sees works over the internet.
    expect(ownModels()).toBeDisabled()
    expect(ownModels()).toHaveTextContent(en.learning.ownBlind)
    expect(everyModel()).not.toHaveTextContent(en.learning.blind)
    expect(screen.queryByRole('switch', { name: en.learning.look })).not.toBeInTheDocument()
    await user.click(everyModel())
    await waitFor(() => expect(wishes(sent()[0]!.path)).toMatchObject({ look: 'true', local_only: 'false' }))
  })

  it('says so if there is no model at all that sees', async () => {
    const blind = { ...MODELS, providers: MODELS.providers.map((one) => ({ ...one, models: one.models.filter((model) => !model.vision) })) }
    const { user } = await openLibrary([], { 'GET models': () => json(blind) })
    await pick(user, new File(['png'], 'sxema.png', { type: 'image/png' }), new File(['pdf'], 'kitob.pdf', { type: 'application/pdf' }))
    expect(everyModel()).toBeEnabled()
    expect(everyModel()).toHaveTextContent(en.learning.blind)
    expect(ownModels()).toHaveTextContent(en.learning.ownBlind)
  })

  it('leads to what is there already', async () => {
    const { user } = await openLibrary([BOOK], {
      'POST sources/file': () => json({ error: { code: 'source_known', detail: 'book' } }, 409),
    })
    await pick(user, new File(['pdf'], 'nusxa.pdf', { type: 'application/pdf' }))
    await user.click(everyModel())
    const there = (await screen.findByRole('heading', { name: en.learning.there })).closest('section')!
    expect(within(there).getByRole('link', { name: 'Fizika.pdf' })).toHaveAttribute('href', '/learning/sources/book')
    expect(there).toHaveTextContent(en.learning.broughtAs('nusxa.pdf'))
    // Argus knows it, so it is no trouble.
    expect(screen.queryByRole('heading', { name: en.learning.trouble })).not.toBeInTheDocument()
    await user.click(within(there).getByRole('button', { name: `${en.shell.close}: nusxa.pdf` }))
    expect(there).not.toBeInTheDocument()
  })

  it('begins from the command field on any page', async () => {
    const { user, sent, path } = await openLibrary([], {}, '/learning/known')
    await user.keyboard('{Control>}k{/Control}')
    await user.type(screen.getByRole('combobox'), 'https://react.dev/learn')
    expect(screen.getAllByRole('option')[0]).toHaveTextContent(en.commands.learn('https://react.dev/learn'))
    await user.keyboard('{Enter}')
    const dialog = await screen.findByRole('dialog', { name: en.learning.newLinks(1) })
    expect(dialog).toHaveTextContent('https://react.dev/learn')
    expect(path()).toBe('/learning')
    expect(sent()).toEqual([])
  })

  it('knows an address from an explanation', () => {
    for (const address of ['https://uz.wikipedia.org/wiki/Fotosintez', 'docs.python.org/3', 'www.example.uz', 'github.com/pallets/flask'])
      expect(isAddress(address)).toBe(true)
    for (const words of ['Suv 100 gradusda qaynaydi.', 'v1.2', 'a.', 'https://', 'uz.wikipedia.org va boshqalar'])
      expect(isAddress(words)).toBe(false)
    expect(lessonsIn('a.uz\n\n b.uz \na.uz')).toEqual([{ address: 'a.uz' }, { address: 'b.uz' }])
    expect(lessonsIn('# Suv:\nU qaynaydi.')).toEqual([{ name: 'Suv', text: '# Suv:\nU qaynaydi.' }])
    expect(lessonsIn(' \n ')).toEqual([])
    const [long] = lessonsIn('Bu juda uzun birinchi satr, unda hech qanday nuqta yoʻq va u hech qachon tugamaydigandek koʻrinadi')
    expect(long).toMatchObject({ name: 'Bu juda uzun birinchi satr, unda hech qanday nuqta yoʻq va u hech…' })
  })
})

describe('old addresses', () => {
  it('lead to where a document is now', async () => {
    const { router } = openApp('/knowledge?d=book&p=42', {
      'GET sources': () => json([BOOK]),
      'GET sources/book': () => json({ source: BOOK, passages: [], pictures: [] } satisfies SourceText),
    })
    await screen.findByRole('heading', { level: 1, name: 'Fizika.pdf' })
    expect(router.state.location).toMatchObject({ pathname: '/learning/sources/book', search: '?p=42' })
  })

  it('lead to the library if they name none', async () => {
    const { path } = openApp('/knowledge')
    await screen.findByRole('heading', { level: 1, name: en.nav.learning })
    expect(path()).toBe('/learning')
  })
})
