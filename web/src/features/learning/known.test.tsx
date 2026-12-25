import { screen, waitFor, within } from '@testing-library/react'
import type { LearnedOverview, Note } from '../../api/client'
import en from '../../i18n/en'
import { failure, json, learnedOf, note, noteCount, sourceOf } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })

const BOOK = sourceOf('Fizika.pdf', { id: 'book', subject_id: 'subject', studied: 3 })
const ARTICLE = sourceOf('Maqola', { id: 'article', kind: 'page', address: 'https://a.uz/suv', studied: 1 })
const HEAT = { id: 'heat', name: 'Issiqlik', notes: noteCount({ approved: 2, draft: 1 }), source_ids: ['book'] }
const LIGHT = { id: 'light', name: 'Yorugʻlik', notes: noteCount({ approved: 1 }), source_ids: [] }

const BOILING = note('Suv 100 °C da qaynaydi.', { id: 'boiling', topic_id: 'heat', source_id: 'book', passage_id: 1, page: 7, quote: 'Suv 100 gradusda qaynaydi.' })
const OTHER = note('Suv 90 °C da qaynaydi.', { id: 'other', topic_id: 'heat', source_id: 'article', passage_id: 9, quote: 'Suv 90 °C da qaynaydi.' })
const OWN = note('Muz suvdan yengil.', { id: 'own', topic_id: 'heat', local_only: true })
const DRAFT = note('Bugʻ koʻrinmas.', { id: 'draft', topic_id: 'heat', source_id: 'book', passage_id: 2, page: 8, status: 'draft' })

/** The page, with a server that keeps the overview and the statements. */
async function openKnown(
  overview: LearnedOverview,
  kept: Note[],
  handlers: Parameters<typeof openApp>[1] = {},
  search = '',
) {
  let state = overview
  let notes = kept
  const app = openApp(`/learning/known${search}`, {
    'GET sources': () => json([BOOK, ARTICLE]),
    'GET learned': () => json(state),
    'GET notes': ({ path }) => {
      const about = new URLSearchParams(path.split('?')[1])
      return json(notes.filter((one) => (about.has('waiting') ? one.status === 'draft' : one.topic_id === about.get('topic_id'))))
    },
    'PATCH notes/': ({ path, body }) => {
      const id = path.split('/')[1]
      notes = notes.map((one) => (one.id === id ? { ...one, ...(body as object) } : one))
      return json(notes.find((one) => one.id === id))
    },
    ...handlers,
  })
  await screen.findByRole('navigation', { name: en.nav.learning })
  const sent = () => app.server.calls.filter((call) => call.method !== 'GET').map(({ method, path, body }) => ({ method, path, body }))
  const change = (next: LearnedOverview, others = notes) => {
    state = next
    notes = others
    return json(next)
  }
  return { ...app, sent, change }
}

const topics = () => screen.getByRole('navigation', { name: en.learning.subjects })
const said = (text: string) => screen.getByRole('button', { name: new RegExp(`^${text}`) })

describe('what was learned', () => {
  it('begins with what waits for the user, by source', async () => {
    const { user, router } = await openKnown(learnedOf([HEAT, LIGHT]), [BOILING, OWN, DRAFT])
    expect(await screen.findByRole('link', { name: 'Fizika.pdf' })).toHaveAttribute('href', '/learning/sources/book')
    expect(screen.queryByText(BOILING.text)).not.toBeInTheDocument()
    expect(within(topics()).getAllByRole('button').map((one) => one.textContent)).toEqual([`${en.learning.waiting}1`, '', 'Issiqlik3', 'Yorugʻlik1'])
    await user.click(said('Bugʻ'))
    expect(screen.getByRole('link', { name: `${en.learning.showPlace}: page 8` })).toHaveAttribute('href', '/learning/sources/book?n=draft')

    await user.click(within(topics()).getByRole('button', { name: /^Issiqlik/ }))
    expect(router.state.location.search).toBe('?t=heat')
    await waitFor(() => expect(said('Suv 100')).toHaveTextContent('Fact, Fizika.pdf'))
    expect(said('Muz')).toHaveTextContent(`Fact, ${en.learning.ownWords}, ${en.learning.onlyHere}`)
    await user.click(said('Suv 100'))
    expect(screen.getByText('Suv 100 gradusda qaynaydi.').tagName).toBe('Q')
    expect(router.state.location.search).toBe('?t=heat&n=boiling')
  })

  it('finds the topic of a statement that a link names', async () => {
    const { router } = await openKnown(learnedOf([LIGHT, { ...HEAT, notes: noteCount({ approved: 2 }) }]), [BOILING, OWN], {
      'GET notes/own': () => json(OWN),
    }, '?n=own')
    await waitFor(() => expect(router.state.location.search).toBe('?t=heat&n=own'))
    expect(await screen.findByRole('button', { name: /^Muz/ })).toHaveAttribute('aria-expanded', 'true')
  })

  it('says so if a linked statement is gone', async () => {
    const { router } = await openKnown(learnedOf([LIGHT]), [], { 'GET notes/gone': () => failure('not_found', 404) }, '?n=gone')
    expect(await screen.findByText(en.errors.not_found)).toBeInTheDocument()
    expect(router.state.location.search).toBe('')
  })

  it('can be left out of the answers, and deleted', async () => {
    const { user, sent } = await openKnown(learnedOf([HEAT]), [OWN], { 'POST notes/delete': () => json(1) }, '?t=heat&n=own')
    await user.click(await screen.findByRole('button', { name: en.learning.pause }))
    await waitFor(() => expect(said('Muz')).toHaveTextContent(en.learning.paused))
    await user.click(button(en.learning.resume))
    await screen.findByRole('button', { name: en.learning.pause })
    await user.click(button(en.learning.remove))
    const asked = screen.getByRole('dialog', { name: en.learning.removeNoteTitle })
    // It rests on no source, so nothing is said about one.
    expect(asked).not.toHaveTextContent(en.learning.removeNoteText)
    await user.click(within(asked).getByRole('button', { name: en.learning.remove }))
    await waitFor(() => expect(sent()).toHaveLength(3))
    expect(sent().map(({ body }) => body)).toEqual([{ status: 'paused' }, { status: 'approved' }, { ids: ['own'] }])
  })
})

describe('contradictions', () => {
  const opposed = learnedOf([HEAT], { conflicts: [{ a: BOILING, b: OTHER, reason: '100 °C, 90 °C', found_at: 1_000 }], uncompared: 0 })

  it('stand side by side until the user decides', async () => {
    const app = await openKnown(opposed, [BOILING, OTHER], {
      'POST notes/settle': () => app.change({ ...opposed, conflicts: [] }, [BOILING, { ...OTHER, status: 'paused' }]),
    }, '?t=heat')
    const panel = (await screen.findByRole('heading', { name: en.learning.conflicts })).closest('section')!
    expect(panel).toHaveTextContent('100 °C, 90 °C')
    expect(within(panel).getByRole('link', { name: 'Fizika.pdf' })).toHaveAttribute('href', '/learning/sources/book?n=boiling')
    expect(within(panel).getByRole('link', { name: 'Maqola' })).toHaveAttribute('href', '/learning/sources/article?n=other')
    // The second one only repeats its source, so the words stand there once.
    expect(within(panel).getAllByText(/90 °C da qaynaydi/)).toHaveLength(1)
    await app.user.click(within(panel).getAllByRole('button', { name: en.learning.thisOne })[0]!)
    await waitFor(() => expect(panel).not.toBeInTheDocument())
    expect(app.sent()).toEqual([{ method: 'POST', path: 'notes/settle', body: { a: 'boiling', b: 'other', keep: 'a' } }])
    await waitFor(() => expect(said('Suv 90')).toHaveTextContent(en.learning.paused))
  })

  it('are looked for on request', async () => {
    const app = await openKnown({ ...opposed, conflicts: [], uncompared: 3 }, [BOILING], {
      'POST notes/compare': () => app.change({ ...opposed, uncompared: 1 }),
    })
    expect(await screen.findByText(en.learning.uncompared(3))).toBeInTheDocument()
    await app.user.click(button(en.learning.compare))
    expect(await screen.findByText(en.learning.compared(1))).toBeInTheDocument()
    expect(screen.getByText(en.learning.uncompared(1))).toBeInTheDocument()
    // The last one may only be seen by a model on this computer.
    expect(screen.getByText(en.learning.stillHidden)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: en.learning.conflicts })).toBeInTheDocument()
  })

  it('say so if they could not be looked for', async () => {
    const { user } = await openKnown({ ...opposed, conflicts: [], uncompared: 3 }, [], { 'POST notes/compare': () => failure('no_models', 503) })
    await user.click(await screen.findByRole('button', { name: en.learning.compare }))
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.no_models)
    expect(screen.getByText(en.learning.uncompared(3))).toBeInTheDocument()
  })
})

describe('subjects and topics', () => {
  const quiet = { ...HEAT, notes: noteCount({ approved: 2 }) }
  const open = async (user: ReturnType<typeof openApp>['user'], of: string, name: string) => {
    await user.click(await screen.findByRole('button', { name: `${en.history.actions}: ${of}` }))
    await user.click(button(name))
  }

  it('are put together, and the statements move', async () => {
    const both = learnedOf([quiet, LIGHT])
    const app = await openKnown(both, [BOILING, OWN], {
      'PATCH topics/heat': () => app.change(learnedOf([{ ...LIGHT, notes: noteCount({ approved: 3 }) }]), [BOILING, OWN].map((one) => ({ ...one, topic_id: 'light' }))),
    }, '?t=heat')
    await open(app.user, 'Issiqlik', en.learning.mergeTopic)
    const dialog = screen.getByRole('dialog', { name: en.learning.mergeTopic })
    expect(dialog).toHaveTextContent(en.learning.mergeText('Issiqlik', 2))
    const into = within(dialog).getByRole('combobox', { name: en.learning.topic })
    expect(within(into).getAllByRole('option').map((one) => one.textContent)).toEqual([en.learning.topic, 'Yorugʻlik'])
    expect(within(dialog).getByRole('button', { name: en.learning.add })).toBeDisabled()
    await app.user.selectOptions(into, 'Yorugʻlik')
    await app.user.click(within(dialog).getByRole('button', { name: en.learning.add }))
    await waitFor(() => expect(app.router.state.location.search).toBe('?t=light'))
    expect(app.sent()).toEqual([{ method: 'PATCH', path: 'topics/heat', body: { into: 'light' } }])
    expect(await screen.findByRole('heading', { level: 2, name: 'Yorugʻlik' })).toBeInTheDocument()
    expect(await screen.findByText(OWN.text)).toBeInTheDocument()
  })

  it('get another name', async () => {
    const app = await openKnown(learnedOf([quiet]), [OWN], {
      'PATCH topics/heat': () => app.change(learnedOf([{ ...quiet, name: 'Harorat' }])),
      'PATCH subjects/subject': () => app.change({ ...learnedOf([]), subjects: [{ id: 'subject', name: 'Fan', topics: [] }] }),
    }, '?t=heat')
    await open(app.user, 'Issiqlik', en.learning.renameTopic)
    const field = screen.getByRole('textbox', { name: en.learning.name })
    expect(field).toHaveValue('Issiqlik')
    await app.user.clear(field)
    await app.user.type(field, 'Harorat{Enter}')
    expect(await screen.findByRole('heading', { level: 2, name: 'Harorat' })).toBeInTheDocument()
    await open(app.user, 'Fizika', en.learning.renameTopic)
    await app.user.clear(screen.getByRole('textbox', { name: en.learning.name }))
    await app.user.type(screen.getByRole('textbox', { name: en.learning.name }), 'Fan{Enter}')
    await waitFor(() => expect(app.sent().map(({ path, body }) => [path, body])).toEqual([['topics/heat', { name: 'Harorat' }], ['subjects/subject', { name: 'Fan' }]]))
  })

  it('are deleted with everything in them, but only after asking', async () => {
    const app = await openKnown(learnedOf([quiet]), [BOILING, OWN], { 'DELETE topics/heat': () => app.change(learnedOf([]), []) }, '?t=heat')
    await open(app.user, 'Issiqlik', en.learning.removeTopic)
    const asked = screen.getByRole('dialog', { name: en.learning.removeTopicTitle('Issiqlik') })
    expect(asked).toHaveTextContent(en.learning.removeTopicText(2))
    expect(app.sent()).toEqual([])
    await app.user.click(within(asked).getByRole('button', { name: en.learning.removeTopic }))
    expect(await screen.findByText(en.learning.notesNone)).toBeInTheDocument()
    expect(app.router.state.location.search).toBe('')
    // The button that led here is gone. The focus must not get lost with it.
    await waitFor(() => expect(screen.getByRole('heading', { level: 1 })).toHaveFocus())
  })
})

describe('statements of the user', () => {
  it('begin a topic of their own', async () => {
    const made = note('Quyosh nuri 8 daqiqada yetib keladi.', { id: 'made', topic_id: 'sun' })
    const app = await openKnown(learnedOf([]), [], {
      'POST notes': () => {
        app.change(learnedOf([{ id: 'sun', name: 'Quyosh', notes: noteCount({ approved: 1 }) }]), [made])
        return json(made, 201)
      },
    })
    await app.user.click(await screen.findByRole('button', { name: en.learning.addNote }))
    const dialog = screen.getByRole('dialog', { name: en.learning.addNote })
    await app.user.type(within(dialog).getByRole('textbox', { name: en.learning.statement }), made.text)
    expect(within(dialog).getByRole('button', { name: en.learning.add })).toBeDisabled()
    await app.user.type(within(dialog).getByRole('textbox', { name: en.learning.newTopic }), 'Quyosh')
    await app.user.click(within(dialog).getByRole('switch', { name: en.learning.localModels }))
    await app.user.click(within(dialog).getByRole('button', { name: en.learning.add }))
    await waitFor(() => expect(app.router.state.location.search).toBe('?t=sun&n=made'))
    expect(app.sent()[0]!.body).toEqual({
      text: made.text, kind: 'fact', quote: null, topic_id: null, topic: 'Quyosh', subject_id: null, corrects: null, local_only: true,
    })
    await waitFor(() => expect(said('Quyosh nuri')).toHaveAttribute('aria-expanded', 'true'))
  })
})
