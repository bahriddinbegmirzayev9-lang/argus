import { screen, waitFor, within } from '@testing-library/react'
import type { SearchResult, Summary } from '../../api/client'
import en from '../../i18n/en'
import { make } from '../../i18n/formats'
import { answer, conversation, failure, json, memory, message } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'
import { fileName, toMarkdown } from './markdownFile'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

const DAY = 86_400_000
const entry = (title: string, values: Partial<Summary> = {}): Summary =>
  conversation([], { title, updated_at: Date.now(), preview: `${title} haqida`, ...values })
const row = (title: string) => screen.getByText(title).closest('li')!

/** The list with these conversations, and a server that applies changes to them. */
async function openList(...items: Summary[]) {
  const app = openApp('/conversations', {
    'GET conversations?': () => json({ conversations: items, next: null }),
    'GET conversations': () => json({ conversations: items, next: null }),
  })
  for (const item of items) {
    app.server.on(`PATCH conversations/${item.id}`, ({ body }) => json({ ...item, ...(body as object) }))
    app.server.on(`DELETE conversations/${item.id}`, () => new Response(null, { status: 204 }))
  }
  if (items[0]) await screen.findByText(items[0].title)
  const menu = async (title: string, choice: string) => {
    await app.user.click(screen.getByRole('button', { name: `${en.history.actions}: ${title}` }))
    await app.user.click(within(row(title)).getByRole('button', { name: choice }))
  }
  return { ...app, menu }
}

describe('the list', () => {
  it('is sorted under headings people would use', async () => {
    const now = Date.now()
    await openList(
      entry('Muhim', { pinned: true, updated_at: now - 40 * DAY }),
      entry('Bugungi'),
      entry('Kechagi', { updated_at: now - DAY }),
      entry('Eski', { updated_at: now - 40 * DAY }),
    )
    const headings = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(headings).toEqual([en.history.pinned, en.history.today, en.history.yesterday, en.history.older])
    expect(screen.getByRole('link', { name: /Bugungi/ })).toHaveAttribute('href', expect.stringMatching(/^\/c\//))
  })

  it('says when there is nothing yet', async () => {
    const { user } = await openList()
    expect(await screen.findByText(en.history.empty)).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: en.history.archive }))
    expect(await screen.findByText(en.history.emptyArchive)).toBeInTheDocument()
  })

  it('loads more on request, without repeating any', async () => {
    const [first, second] = [entry('Birinchi'), entry('Ikkinchi')]
    const { user, server } = await openList(first)
    server.on('GET conversations', ({ path }) =>
      json(path.includes('after=') ? { conversations: [first, second], next: null } : { conversations: [first], next: 'n1' }),
    )
    await user.click(screen.getByRole('radio', { name: en.history.archive }))
    server.on('GET conversations?', ({ path }) =>
      json(path.includes('after=') ? { conversations: [first, second], next: null } : { conversations: [first], next: 'n1' }),
    )
    await user.click(screen.getByRole('radio', { name: en.history.active }))
    await user.click(await screen.findByRole('button', { name: en.history.more }))
    expect(await screen.findByText('Ikkinchi')).toBeInTheDocument()
    expect(screen.getAllByText('Birinchi')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: en.history.more })).not.toBeInTheDocument()
  })
})

describe('the menu of a conversation', () => {
  it('renames, with the field ready to type in', async () => {
    const { user, menu, server } = await openList(entry('Eski nom'))
    await menu('Eski nom', en.history.rename)
    const field = screen.getByRole('textbox', { name: en.history.name })
    expect(field).toHaveFocus()
    await user.keyboard('Yangi nom{Enter}')
    expect(await screen.findByText('Yangi nom')).toBeInTheDocument()
    expect(server.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ title: 'Yangi nom' })
    expect(screen.queryByRole('dialog', { name: en.history.rename })).not.toBeInTheDocument()
  })

  it('says in the dialog why a change failed, and keeps what was typed', async () => {
    const item = entry('Eski nom')
    const { user, menu, server } = await openList(item)
    server.on(`PATCH conversations/${item.id}`, () => failure('internal', 500))
    await menu('Eski nom', en.history.rename)
    await user.keyboard('Yangi nom{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.internal)
    expect(screen.getByRole('textbox', { name: en.history.name })).toHaveValue('Yangi nom')
  })

  it('moves to a new group', async () => {
    const { user, menu } = await openList(entry('Suhbat'))
    await menu('Suhbat', en.history.move)
    expect(screen.getByRole('textbox', { name: en.history.groupName })).toHaveFocus()
    await user.keyboard('Ish{Enter}')
    await waitFor(() => expect(within(row('Suhbat')).getByText('Ish')).toBeInTheDocument())
  })

  it('takes an archived conversation out of the list', async () => {
    const { menu } = await openList(entry('Suhbat'), entry('Boshqa'))
    await menu('Suhbat', en.history.toArchive)
    await waitFor(() => expect(screen.queryByText('Suhbat')).not.toBeInTheDocument())
    expect(screen.getByText('Boshqa')).toBeInTheDocument()
  })

  it('deletes only after a question whose safe answer is ready', async () => {
    const { user, menu, server } = await openList(entry('Suhbat'))
    const deletions = () => server.calls.filter((c) => c.method === 'DELETE')
    await menu('Suhbat', en.history.remove)
    expect(screen.getByText(en.history.removeText('Suhbat'))).toBeInTheDocument()
    expect(screen.getByRole('button', { name: en.chat.cancel })).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(deletions()).toHaveLength(0)

    await menu('Suhbat', en.history.remove)
    await user.click(within(screen.getByRole('dialog', { name: en.history.removeTitle })).getByRole('button', { name: en.history.remove }))
    await waitFor(() => expect(screen.queryByText('Suhbat')).not.toBeInTheDocument())
    expect(deletions()).toHaveLength(1)
  })

  it('offers to forget what was learned in it, but only if there is something', async () => {
    const [taught, other] = [entry('Tanishuv', { memories: 2 }), entry('Hisob')]
    const { user, menu, server } = await openList(taught, other)
    await menu('Hisob', en.history.remove)
    expect(within(screen.getByRole('dialog', { name: en.history.removeTitle })).queryByRole('checkbox')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: en.chat.cancel }))
    await menu('Tanishuv', en.history.remove)
    const dialog = within(screen.getByRole('dialog', { name: en.history.removeTitle }))
    const forget = dialog.getByRole('checkbox', { name: en.history.removeLearned(2) })
    expect(forget).not.toBeChecked()
    await user.click(forget)
    await user.click(dialog.getByRole('button', { name: en.history.remove }))
    await waitFor(() => expect(server.calls.at(-1)).toMatchObject({ method: 'DELETE', path: `conversations/${taught.id}?forget=true` }))
  })

  it('has a note written about it, and leads there', async () => {
    const [item, without] = [entry('Reja'), entry('Sir', { uses_memory: false })]
    const { user, menu, server, path } = await openList(item, without)
    const note = memory('Reja haqida gaplashildi.', { category: 'summary' })
    server.on(`POST conversations/${item.id}/remember`, () => json(note, 201))
    await user.click(screen.getByRole('button', { name: `${en.history.actions}: Sir` }))
    expect(within(row('Sir')).queryByRole('button', { name: en.recall.keep })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: `${en.history.actions}: Sir` }))
    await menu('Reja', en.recall.keep)
    const notice = (await screen.findByText(en.recall.kept)).parentElement!
    await user.click(within(notice).getByRole('button', { name: en.recall.show }))
    await waitFor(() => expect(path()).toBe('/memory'))
  })
})

describe('search', () => {
  it('marks the words that were found and leads to the message', async () => {
    const item = entry('Hisob')
    const result: SearchResult = {
      conversation: item,
      title: [{ text: 'Hisob', hit: false }],
      hits: [{
        message_id: 'm7', role: 'assistant', created_at: Date.now(),
        fragments: [{ text: 'Jami ', hit: false }, { text: 'byudjet', hit: true }, { text: ' shu', hit: false }],
      }],
    }
    const { user, server } = await openList(item)
    server.on('GET search', () => json([result]))
    await user.type(screen.getByRole('searchbox'), ' byudjet ')
    expect((await screen.findByText('byudjet')).tagName).toBe('MARK')
    expect(screen.getByRole('link', { name: /Jami byudjet shu/ })).toHaveAttribute('href', `/c/${item.id}?m=m7`)
    // One question after the typing, not one for every letter.
    expect(server.calls.filter((c) => c.path.startsWith('search')).map((c) => c.path)).toEqual(['search?q=byudjet'])

    await user.keyboard('{Escape}')
    expect(screen.getByRole('searchbox')).toHaveValue('')
    expect(await screen.findByText('Hisob haqida')).toBeInTheDocument()
  })

  it('says when nothing was found', async () => {
    const { user, server } = await openList()
    server.on('GET search', () => json([]))
    await user.type(screen.getByRole('searchbox'), 'qwz')
    expect(await screen.findByText(en.history.nothing('qwz'))).toBeInTheDocument()
  })
})

describe('a saved file', () => {
  it('has a name that every file system accepts', () => {
    expect(fileName('Byudjet: 2026/27 "yakuniy"?')).toBe('Byudjet 2026 27 yakuniy.md')
    expect(fileName('../../etc/passwd')).toBe('etc passwd.md')
    expect(fileName('...')).toBe('Argus.md')
    expect(fileName('a'.repeat(300))).toHaveLength(83)
  })

  it('has who wrote what, when and with which files', () => {
    const at = new Date(2026, 11, 22, 9, 5).getTime()
    const question = message({
      content: 'Savol', created_at: at,
      attachments: [{ id: 'f', name: 'hisob.pdf', kind: 'document', media_type: 'application/pdf', size: 1, width: null, height: null, pages: 2, text_chars: 9, text_cut: false }],
    })
    const talk = conversation([question, answer({ content: '**Javob**', created_at: at })], { title: 'Sarlavha' })
    const lines = toMarkdown(talk, en, make('uz')).split('\n').filter(Boolean)
    expect(lines).toEqual([
      '# Sarlavha',
      `## ${en.chat.you} (2026-yil 22-dekabr, 09:05)`,
      '- hisob.pdf',
      'Savol',
      `## ${en.chat.answer} (small, 2026-yil 22-dekabr, 09:05)`,
      '**Javob**',
    ])
  })
})
