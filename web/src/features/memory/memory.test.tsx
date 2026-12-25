import { act, screen, waitFor, within } from '@testing-library/react'
import type { ImportPreview, Memory, MemoryOverview, Trial } from '../../api/client'
import en from '../../i18n/en'
import { memories } from '../../state/memories'
import { failure, json, memory, overview } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })
const none = () => new Response(null, { status: 204 })

/** The page, with a server that keeps what is changed. */
async function openMemory(
  kept: Memory[],
  values: Partial<MemoryOverview> = {},
  handlers: Parameters<typeof openApp>[1] = {},
  address = '/memory',
) {
  let state = overview(kept, values)
  const idOf = (path: string) => path.split('/')[1]!
  const set = (id: string, change: (memory: Memory) => Memory | null) => {
    state = { ...state, memories: state.memories.flatMap((m) => (m.id === id ? (change(m) ?? []) : m)) }
    return state.memories.find((m) => m.id === id)
  }
  const app = openApp(address, {
    'GET memories': () => json(state),
    'PATCH memories/': ({ path, body }) => json(set(idOf(path), (m) => ({ ...m, ...(body as object) }))),
    'DELETE memories/': ({ path }) => (set(idOf(path), () => null), none()),
    'DELETE memories': () => {
      const count = state.memories.length
      state = { ...state, memories: [] }
      return json(count)
    },
    'POST memories': ({ body }) => {
      const added = memory('', { ...(body as object), created_at: Date.now() })
      state = { ...state, memories: [...state.memories, added] }
      return json(added, 201)
    },
    'PUT memories/policy': ({ body }) => {
      state = { ...state, policy: body as MemoryOverview['policy'] }
      return json(state.policy)
    },
    ...handlers,
  })
  await screen.findByRole('heading', { level: 2, name: en.memory.policy })
  /** The bodies that were sent to a path. */
  const bodies = (method: string, path: string) =>
    app.server.calls.filter((c) => c.method === method && c.path === path).map((c) => c.body)
  return { ...app, bodies }
}

const TEA = memory('Choyni shakarsiz ichaman.', { category: 'preference', importance: 'high', cues: ['чай', 'ichimlik'] })
const HOME = memory('Men Samarqandda yashayman.', { created_at: Date.now() - 1000, local_only: true, cues: ['shahar', 'город'] })
const list = () => screen.getByRole('list', { name: /memor/ })
const row = (text: string) => within(list()).getByRole('button', { name: new RegExp(text) })

describe('the list', () => {
  it('shows the newest first, with what is special about each', async () => {
    await openMemory([TEA, HOME])
    const rows = within(list()).getAllByRole('button')
    expect(rows[0]).toHaveTextContent('Men Samarqandda yashayman.')
    expect(rows[0]).toHaveTextContent(en.memory.localOnly)
    expect(rows[1]).toHaveTextContent(en.memory.importances.high)
  })

  it('finds a memory in any alphabet and through the words that bring it to mind', async () => {
    const { user } = await openMemory([TEA, HOME])
    const field = screen.getByRole('searchbox', { name: en.memory.search })
    for (const [query, found] of [['самарқанд', HOME.text], ['shaxar', HOME.text], ['ichim', TEA.text]] as const) {
      await user.clear(field)
      await user.type(field, query)
      expect(within(list()).getAllByRole('button')).toHaveLength(1)
      expect(list()).toHaveTextContent(found)
    }
    await user.clear(field)
    await user.type(field, 'velosiped')
    expect(screen.getByText(en.memory.nothing('velosiped'))).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(within(list()).getAllByRole('button')).toHaveLength(2)
  })

  it('can be narrowed to one kind', async () => {
    const { user } = await openMemory([TEA, HOME])
    await user.selectOptions(screen.getByRole('combobox', { name: en.memory.category }), 'preference')
    expect(within(list()).getAllByRole('button')).toHaveLength(1)
    expect(row('Choyni')).toBeInTheDocument()
  })

  it('opens the memory that a link or its star points at, whatever is searched for', async () => {
    const { user } = await openMemory([TEA, HOME], {}, {}, `/memory?m=${TEA.id}`)
    expect(row('Choyni')).toHaveAttribute('aria-expanded', 'true')
    await user.type(screen.getByRole('searchbox'), 'choy')
    const stars = [...document.querySelectorAll('figure g[transform]')]
    const star = stars.find((s) => s.hasAttribute('data-local'))!
    await user.hover(star)
    expect(document.querySelector('figcaption')).toHaveTextContent(HOME.text)
    await user.click(star)
    expect(row('Samarqandda')).toHaveAttribute('aria-expanded', 'true')
    expect(row('Choyni')).toHaveAttribute('aria-expanded', 'false')
  })

  it('looks again for as long as the server is working on new memories', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let working = true
    const { server } = await openMemory([TEA], {}, { 'GET memories': () => json(overview([TEA], { working })) })
    expect(screen.getByText(en.memory.working)).toBeInTheDocument()
    working = false
    await act(() => vi.advanceTimersByTimeAsync(2500))
    expect(screen.queryByText(en.memory.working)).not.toBeInTheDocument()
    const asked = server.calls.length
    await act(() => vi.advanceTimersByTimeAsync(10_000))
    expect(server.calls).toHaveLength(asked)
  })

  it('says why there is nothing', async () => {
    await openMemory([])
    expect(screen.getByText(en.memory.empty)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: en.memory.forgetAll })).not.toBeInTheDocument()
  })
})

describe('one memory', () => {
  it('is added, and opened at once', async () => {
    const { user, bodies } = await openMemory([TEA])
    await user.click(button(en.memory.add))
    const dialog = screen.getByRole('dialog', { name: en.memory.add })
    expect(within(dialog).getByRole('textbox')).toHaveFocus()
    await user.keyboard('Velosipedda yuraman.')
    await user.click(within(dialog).getByRole('switch', { name: en.memory.localOnly }))
    await user.click(within(dialog).getByRole('button', { name: en.memory.remember }))
    await waitFor(() => expect(row('Velosipedda')).toHaveAttribute('aria-expanded', 'true'))
    expect(bodies('POST', 'memories')).toEqual([
      { text: 'Velosipedda yuraman.', category: 'person', importance: 'normal', local_only: true, expires_at: null },
    ])
  })

  it('says why it was not added, and keeps the words', async () => {
    const { user } = await openMemory([], {}, { 'POST memories': () => failure('secret') })
    await user.click(button(en.memory.add))
    await user.keyboard('Parolim: Qwerty2026!{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.secret)
    expect(screen.getByDisplayValue('Parolim: Qwerty2026!')).toBeInTheDocument()
  })

  it('saves only the words that were changed, and nothing if that is taken back', async () => {
    const { user, bodies } = await openMemory([TEA], {}, {}, `/memory?m=${TEA.id}`)
    const text = screen.getByRole('textbox', { name: en.memory.text })
    await user.type(text, ' Limon bilan.')
    await user.click(button(en.chat.cancel))
    expect(text).toHaveValue(TEA.text)
    expect(screen.queryByRole('button', { name: en.history.save })).not.toBeInTheDocument()

    const cues = screen.getByRole('textbox', { name: en.memory.cues })
    await user.clear(cues)
    await user.type(cues, 'choy, limon , choy,,{Enter}')
    await waitFor(() => expect(bodies('PATCH', `memories/${TEA.id}`)).toEqual([{ cues: ['choy', 'limon'] }]))
    await user.clear(screen.getByRole('textbox', { name: en.memory.text }))
    await user.keyboard('Choyni limon bilan ichaman.{Enter}')
    await waitFor(() => expect(row('limon bilan')).toBeInTheDocument())
    expect(bodies('PATCH', `memories/${TEA.id}`)[1]).toEqual({ text: 'Choyni limon bilan ichaman.' })
  })

  it('changes at once with every choice', async () => {
    const { user, bodies } = await openMemory([TEA], {}, {}, `/memory?m=${TEA.id}`)
    await user.click(screen.getByRole('switch', { name: en.memory.localOnly }))
    await user.click(screen.getByRole('switch', { name: en.memory.inUse }))
    await user.selectOptions(screen.getByRole('combobox', { name: en.memory.recalled }), 'low')
    await waitFor(() => expect(screen.getByRole('switch', { name: en.memory.inUse })).not.toBeChecked())
    expect(bodies('PATCH', `memories/${TEA.id}`)).toEqual([{ local_only: true }, { status: 'paused' }, { importance: 'low' }])
    await user.selectOptions(screen.getByRole('combobox', { name: en.memory.keep }), '30')
    const [{ expires_at }] = bodies('PATCH', `memories/${TEA.id}`).slice(-1) as [{ expires_at: number }]
    expect(Math.round((expires_at - Date.now()) / 86_400_000)).toBe(30)
    // What is said about it in its row would move everything below while it is open.
    expect(row('Choyni')).not.toHaveTextContent(en.memory.paused)
    await user.click(row('Choyni'))
    expect(row('Choyni')).toHaveTextContent(en.memory.paused)
  })

  it('shows where it came from, and brings back what it said before', async () => {
    const learned = memory('Toshkentda yashayman.', {
      former: 1, source: 'conversation', quote: 'Toshkentga koʻchdim', conversation: { id: 'c1', title: 'Koʻchish' },
    })
    const { user, server } = await openMemory(
      [learned],
      {},
      {
        [`GET memories/${learned.id}/history`]: () =>
          json([{ id: 7, text: 'Samarqandda yashayman.', since: 1_000, until: 2_000, changed_by: 'assistant' }]),
        [`POST memories/${learned.id}/history/7`]: () => json({ ...learned, text: 'Samarqandda yashayman.' }),
      },
      `/memory?m=${learned.id}`,
    )
    expect(screen.getByText('Toshkentga koʻchdim')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: en.memory.openConversation })).toHaveAttribute('href', '/c/c1')
    expect(await screen.findByText('Samarqandda yashayman.')).toBeInTheDocument()
    await user.click(button(en.memory.bringBack))
    expect(server.calls.some((c) => c.method === 'POST' && c.path === `memories/${learned.id}/history/7`)).toBe(true)
  })

  it('is deleted only after a second question', async () => {
    const { user, bodies } = await openMemory([TEA], {}, {}, `/memory?m=${TEA.id}`)
    await user.click(button(en.memory.remove))
    const dialog = screen.getByRole('dialog', { name: en.memory.removeTitle })
    // Enter must not delete anything by accident.
    expect(within(dialog).getByRole('button', { name: en.chat.cancel })).toHaveFocus()
    await user.click(within(dialog).getByRole('button', { name: en.chat.cancel }))
    expect(bodies('DELETE', `memories/${TEA.id}`)).toHaveLength(0)
    await user.click(button(en.memory.remove))
    await user.click(within(screen.getByRole('dialog', { name: en.memory.removeTitle })).getByRole('button', { name: en.memory.remove }))
    expect(await screen.findByText(en.memory.gone)).toBeInTheDocument()
    expect(screen.getByText(en.memory.empty)).toBeInTheDocument()
  })
})

describe('a suggestion', () => {
  const suggested = memory('Shanba kunlari suzishga boraman.', { status: 'suggested', source: 'conversation' })

  it('is kept as it is, in other words, or not at all', async () => {
    const accepted: unknown[] = []
    const { user, bodies } = await openMemory([suggested], {}, {
      [`POST memories/${suggested.id}/accept`]: ({ body }) => {
        accepted.push(body)
        return failure('not_found', 404)
      },
    })
    expect(screen.getByRole('heading', { name: en.memory.suggestions })).toBeInTheDocument()
    await user.click(button(en.memory.remember))
    // It was settled in another window meanwhile.
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.not_found)

    await user.click(button(en.chat.edit))
    const words = screen.getByRole('textbox', { name: en.memory.text })
    expect(words).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(screen.getByText(suggested.text)).toBeInTheDocument()
    await user.click(button(en.chat.edit))
    await user.clear(screen.getByRole('textbox', { name: en.memory.text }))
    expect(button(en.memory.remember)).toBeDisabled()
    await user.keyboard('Yakshanba kunlari suzaman.{Enter}')
    await waitFor(() => expect(accepted).toEqual([{ text: null }, { text: 'Yakshanba kunlari suzaman.' }]))

    await user.click(button(en.chat.cancel))
    await user.click(button(en.memory.refuse))
    await waitFor(() => expect(screen.queryByRole('heading', { name: en.memory.suggestions })).not.toBeInTheDocument())
    expect(bodies('DELETE', `memories/${suggested.id}`)).toHaveLength(1)
  })

  it('says what it would replace', async () => {
    const instead = memory('Toshkentda yashayman.', { status: 'suggested', replaces: { id: HOME.id, text: HOME.text } })
    await openMemory([HOME, instead])
    expect(screen.getByText(en.memory.instead(HOME.text))).toBeInTheDocument()
  })
})

describe('contradictions', () => {
  it('are settled by the user', async () => {
    const other = memory('Men Buxoroda yashayman.')
    const { user, bodies } = await openMemory(
      [HOME, other],
      { conflicts: [{ a: HOME.id, b: other.id, reason: 'Ikki xil shahar.', found_at: 1 }] },
      { 'POST memories/conflicts': none },
    )
    expect(screen.getByText('Ikki xil shahar.')).toBeInTheDocument()
    await user.click(screen.getAllByRole('button', { name: en.memory.keepThis })[1]!)
    await user.click(button(en.memory.both))
    await waitFor(() => expect(bodies('POST', 'memories/conflicts')).toHaveLength(2))
    expect(bodies('POST', 'memories/conflicts')).toEqual([
      { a: HOME.id, b: other.id, keep: 'b' },
      { a: HOME.id, b: other.id, keep: 'both' },
    ])
  })

  it('are looked for with the model that would answer, and the user is told where it runs', async () => {
    const { user, bodies } = await openMemory([TEA, HOME], {}, {
      'POST memories/compare': () => json({ conflicts: [], compared: 2 }),
    })
    expect(await screen.findByText(en.memory.compareHint('Small'))).toBeInTheDocument()
    expect(screen.queryByText(en.memory.compareRemote, { exact: false })).not.toBeInTheDocument()
    await user.click(button(en.memory.compare))
    expect(await screen.findByText(en.memory.compared(2))).toBeInTheDocument()
    expect(bodies('POST', 'memories/compare')).toEqual([{ model: 'fake/small' }])
  })
})

describe('trying a question', () => {
  it('shows what would be recalled and why, without asking a model', async () => {
    const trial: Trial = {
      memories: [
        { id: TEA.id, text: TEA.text, always: true, found_by: [] },
        { id: HOME.id, text: HOME.text, always: false, found_by: ['shahar'] },
      ],
      passages: [
        {
          number: 1, passage_id: 4, source_id: 'd1', source: 'menyu.md', kind: 'document', origin: 'text', heading: 'Choylar',
          page: null, path: null, line: null, start_ms: null, end_ms: null, text: 'Choylar\nKoʻk choy 5000',
          fragments: [{ text: 'Choylar\nKoʻk ', hit: false }, { text: 'choy', hit: true }, { text: ' 5000', hit: false }],
        },
      ],
      notes: [],
      withheld: 1,
      model: 'Small',
      local: true,
    }
    const { user, bodies, server } = await openMemory([TEA, HOME], {}, { 'POST recall': () => json(trial) })
    await user.click(screen.getByRole('radio', { name: en.memory.try }))
    await user.type(screen.getByRole('searchbox', { name: en.memory.tryPlaceholder }), 'Qaysi shaharda choy ichsam?')
    expect(await screen.findByText(en.memory.trialFor('Small'))).toBeInTheDocument()
    expect(screen.getByText(en.memory.always)).toBeInTheDocument()
    expect(screen.getByText(en.memory.foundBy('shahar'))).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'menyu.md' })).toHaveAttribute('href', '/learning/sources/d1?p=4')
    expect(screen.getByText('choy').tagName).toBe('MARK')
    // The heading stands in the text that is shown.
    expect(screen.queryByText('Choylar', { exact: true })).not.toBeInTheDocument()
    expect(screen.getByText(en.recall.withheld(1))).toBeInTheDocument()
    expect(bodies('POST', 'recall').at(-1)).toEqual({ text: 'Qaysi shaharda choy ichsam?', model: 'fake/small' })
    expect(server.calls.some((c) => c.path === 'messages')).toBe(false)
    // Both stars are lit on the map.
    expect(document.querySelectorAll('figure g[data-lit]')).toHaveLength(2)
  })
})

describe('memory as a whole', () => {
  it('follows the choices about learning and use', async () => {
    const { user, bodies } = await openMemory([TEA])
    await user.click(screen.getByRole('radio', { name: en.memory.learns.self }))
    expect(await screen.findByText(en.memory.learnHints.self)).toBeInTheDocument()
    await user.selectOptions(screen.getByRole('combobox', { name: en.memory.lifetime }), '90')
    await user.click(screen.getByRole('switch', { name: en.memory.use }))
    await waitFor(() =>
      expect(bodies('PUT', 'memories/policy')).toEqual([
        { learn: 'self', use: true, lifetime_days: null },
        { learn: 'self', use: true, lifetime_days: 90 },
        { learn: 'self', use: false, lifetime_days: 90 },
      ]),
    )
    await user.click(screen.getByRole('radio', { name: en.memory.learns.off }))
    // Nothing is learned, so there is nothing to keep for a while.
    await waitFor(() => expect(screen.queryByRole('combobox', { name: en.memory.lifetime })).not.toBeInTheDocument())
  })

  it('shows what is in a file before anything is added', async () => {
    const candidate = (text: string): ImportPreview['candidates'][number]['memory'] => ({
      text, category: 'person', importance: 'normal', local_only: false, expires_at: null, paused: false, cues: ['uy hayvoni'], created_at: 1_000,
    })
    const [cat, dog] = [candidate('Mushugim bor.'), candidate('Itim bor.')]
    const preview: ImportPreview = {
      candidates: [
        { memory: cat, state: 'new' },
        { memory: dog, state: 'new' },
        { memory: candidate(TEA.text), state: 'known' },
        { memory: candidate('parol: Qwerty2026!'), state: 'secret' },
      ],
      unreadable: 2,
    }
    const { user, bodies } = await openMemory([TEA], {}, {
      'POST memories/import/preview': () => json(preview),
      'POST memories/import': () => json(1, 201),
    })
    await user.upload(screen.getByLabelText(en.memory.import, { selector: 'input' }), new File(['["Mushugim bor."]'], 'notes.json'))
    const dialog = await screen.findByRole('dialog', { name: en.memory.importTitle })
    expect(bodies('POST', 'memories/import/preview')).toEqual([{ text: '["Mushugim bor."]' }])
    expect(within(dialog).getByText(en.memory.importUnreadable(2))).toBeInTheDocument()
    expect(within(dialog).getByText(en.memory.importStates.known)).toBeInTheDocument()
    // What looks like a password must not appear on the screen.
    expect(dialog).not.toHaveTextContent('Qwerty')
    await user.click(within(dialog).getByRole('checkbox', { name: 'Itim bor.' }))
    await user.click(within(dialog).getByRole('button', { name: en.memory.importAction(1) }))
    expect(await screen.findByText(en.memory.imported(1))).toBeInTheDocument()
    expect(bodies('POST', 'memories/import')).toEqual([{ memories: [cat] }])
  })

  it('is forgotten only after a second question that says how much is lost', async () => {
    const { user } = await openMemory([TEA, HOME])
    await user.click(button(en.memory.forgetAll))
    const dialog = screen.getByRole('dialog', { name: en.memory.forgetAllTitle })
    expect(dialog).toHaveTextContent(en.memory.forgetAllText(2))
    await user.click(within(dialog).getByRole('button', { name: en.memory.forgetAll }))
    expect(await screen.findByText(en.memory.forgotten(2))).toBeInTheDocument()
    expect(memories.use.getState().value?.memories).toHaveLength(0)
  })
})
