import { act, screen, waitFor, within } from '@testing-library/react'
import type { CreatorState, JournalEntry } from '../../api/client'
import en from '../../i18n/en'
import { creator } from '../../state/creator'
import { creatorState, entry, failure, json, rule } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const MINUTE = 60_000
const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })
const none = () => new Response(null, { status: 204 })
const SOURCES = rule('Har doim manbalarni koʻrsat.')
const DATES = rule('Write dates as day.month.year')

/** The page, with a server that keeps what is changed and accepts changes only with its token. */
async function openCreator(values: Partial<CreatorState> = {}, entries: JournalEntry[] = [], handlers: Parameters<typeof openApp>[1] = {}) {
  const server = { state: creatorState({ rules: [SOURCES, DATES], ...values }), entries, passphrase: null as string | null }
  const update = (change: Partial<CreatorState>) => void (server.state = { ...server.state, ...change })
  const asCreator =
    (work: (request: { path: string; body: unknown }) => Response): NonNullable<Parameters<typeof openApp>[1]>[string] =>
    (request) =>
      (request.init.headers as Record<string, string>)['x-argus-creator'] === 'token-1' ? work(request) : failure('creator_only', 403)
  const setRules = (rules: CreatorState['rules']) => (update({ rules }), json(rules))
  const idOf = (path: string) => path.split('/')[2]!
  const app = openApp('/creator', {
    'GET creator': () => json(server.state),
    'GET journal': () => json({ entries: server.entries, next: null }),
    'POST creator/on': ({ body }) => {
      if (server.passphrase !== (body as { passphrase: string | null }).passphrase) return failure('wrong_passphrase', 403)
      update({ until: Date.now() + 15 * MINUTE })
      return json({ token: 'token-1', until: server.state.until })
    },
    'POST creator/off': asCreator(() => (update({ until: null }), none())),
    'POST creator/rules': asCreator(({ body }) => setRules([...server.state.rules, rule((body as { text: string }).text)])),
    'PATCH creator/rules/': asCreator(({ path, body }) =>
      setRules(server.state.rules.map((r) => (r.id === idOf(path) ? { ...r, ...(body as object) } : r))),
    ),
    'DELETE creator/rules/': asCreator(({ path }) => {
      const gone = server.state.rules.find((r) => r.id === idOf(path))!
      setRules(server.state.rules.filter((r) => r !== gone))
      server.entries = [entry('rule_deleted', { subject: gone.text, undoable: true }), ...server.entries]
      return none()
    }),
    'PUT creator/rules/order': asCreator(({ body }) =>
      setRules((body as { ids: string[] }).ids.map((id) => server.state.rules.find((r) => r.id === id)!)),
    ),
    'PUT creator/character': asCreator(({ body }) => (update({ character: body as CreatorState['character'] }), json(body))),
    'PUT creator/passphrase': asCreator(({ body }) => {
      server.passphrase = (body as { passphrase: string | null }).passphrase
      update({ locked: server.passphrase !== null })
      return none()
    }),
    ...handlers,
  })
  await screen.findByRole('heading', { level: 2, name: en.creator.rules })
  const turnOn = async () => {
    await app.user.click(button(en.creator.turnOn))
    await screen.findByRole('heading', { level: 2, name: en.creator.on })
  }
  const bodies = (method: string, path: string) =>
    app.server.calls.filter((c) => c.method === method && c.path === path).map((c) => c.body)
  return { ...app, turnOn, bodies, kept: server }
}

const rules = () => within(screen.getByRole('heading', { name: en.creator.rules }).closest('section')!).getAllByRole('listitem')
const shownRules = () => rules().map((item) => within(item).queryByText(/\S{3}/)?.textContent)

describe('Creator Mode', () => {
  it('shows everything while it is off, but lets nothing be changed', async () => {
    await openCreator()
    expect(shownRules()).toEqual([SOURCES.text, DATES.text])
    const use = screen.getByRole('switch', { name: en.creator.ruleInUse(SOURCES.text) })
    expect(use).toBeChecked()
    expect(use).toBeDisabled()
    for (const name of [en.creator.command, en.creator.address, en.creator.instructions]) {
      expect(screen.getByRole('textbox', { name })).toBeDisabled()
    }
    expect(screen.getByRole('combobox', { name: en.creator.tone })).toBeDisabled()
    for (const name of [en.chat.edit, en.creator.remove, en.creator.addRule, en.creator.lockSet]) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument()
    }
  })

  it('proves itself with a token that is kept in no storage of the browser', async () => {
    const { user, turnOn, server } = await openCreator()
    await turnOn()
    // Here, and at the edge of every page.
    expect(screen.getAllByText(en.creator.left(15))).toHaveLength(2)
    await user.click(screen.getByRole('switch', { name: en.creator.ruleInUse(DATES.text) }))
    await waitFor(() => expect(screen.getByRole('switch', { name: en.creator.ruleInUse(DATES.text) })).not.toBeChecked())
    expect(server.calls.find((c) => c.method === 'PATCH')?.headers['x-argus-creator']).toBe('token-1')
    expect(JSON.stringify([{ ...localStorage }, { ...sessionStorage }])).not.toContain('token-1')

    await user.click(button(en.creator.turnOff))
    expect(await screen.findByRole('heading', { name: en.creator.isOff })).toBeInTheDocument()
    await act(() => creator.load())
    expect(server.calls.at(-1)?.headers).not.toHaveProperty('x-argus-creator')
  })

  it('asks for the passphrase, and empties the field when it is wrong', async () => {
    const { user, kept } = await openCreator({ locked: true })
    kept.passphrase = 'qizil olma'
    expect(button(en.creator.turnOn)).toBeDisabled()
    const field = screen.getByLabelText(en.creator.passphrase)
    expect(field).toHaveAttribute('type', 'password')
    await user.type(field, 'yashil olma{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.wrong_passphrase)
    expect(field).toHaveValue('')
    await user.type(field, 'qizil olma{Enter}')
    expect(await screen.findByRole('heading', { name: en.creator.on })).toBeInTheDocument()
  })

  it('stops offering changes when its time is over', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { kept } = await openCreator({ until: Date.now() + 15 * MINUTE })
    expect(button(en.creator.turnOff)).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(5 * MINUTE))
    expect(screen.getAllByText(en.creator.left(10))).toHaveLength(2)
    expect(button(en.creator.turnOff)).toBeInTheDocument()
    kept.state = { ...kept.state, until: null }
    await act(() => vi.advanceTimersByTimeAsync(10 * MINUTE + 1000))
    expect(screen.getByRole('heading', { name: en.creator.isOff })).toBeInTheDocument()
    expect(screen.queryByText(en.creator.left(1))).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: en.creator.addRule })).not.toBeInTheDocument()
  })

  it('notices that it was turned on elsewhere', async () => {
    const { user, turnOn, kept, server } = await openCreator()
    await turnOn()
    server.on('PATCH creator/rules/', () => failure('creator_only', 403))
    kept.state = { ...kept.state, until: null }
    await user.click(screen.getByRole('switch', { name: en.creator.ruleInUse(DATES.text) }))
    expect(await screen.findByRole('heading', { name: en.creator.isOff })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent(en.errors.creator_only)
  })

  it('can be protected with a passphrase that was typed twice', async () => {
    const { user, turnOn, bodies } = await openCreator()
    await turnOn()
    expect(screen.getByText(en.creator.unlocked)).toBeInTheDocument()
    await user.click(button(en.creator.lockSet))
    const dialog = screen.getByRole('dialog', { name: en.creator.lockSet })
    const save = within(dialog).getByRole('button', { name: en.history.save })
    await user.type(within(dialog).getByLabelText(en.creator.lockNew), 'qizil olma')
    await user.type(within(dialog).getByLabelText(en.creator.lockAgain), 'qizil o')
    // So far it is only unfinished.
    expect(within(dialog).queryByRole('alert')).not.toBeInTheDocument()
    await user.type(within(dialog).getByLabelText(en.creator.lockAgain), 'q')
    expect(within(dialog).getByRole('alert')).toHaveTextContent(en.creator.lockDiffers)
    expect(save).toBeDisabled()
    await user.type(within(dialog).getByLabelText(en.creator.lockAgain), '{Backspace}lma')
    await user.click(save)
    expect(await screen.findByText(en.creator.locked)).toBeInTheDocument()
    await user.click(button(en.creator.lockRemove))
    expect(await screen.findByText(en.creator.unlocked)).toBeInTheDocument()
    expect(bodies('PUT', 'creator/passphrase')).toEqual([{ passphrase: 'qizil olma' }, { passphrase: null }])
  })
})

describe('rules', () => {
  it('are added, reworded and put in order', async () => {
    const { user, turnOn, bodies } = await openCreator()
    await turnOn()
    await user.type(screen.getByRole('textbox', { name: en.creator.newRule }), 'Emoji ishlatma.{Enter}')
    await waitFor(() => expect(shownRules()).toHaveLength(3))
    expect(screen.getByRole('textbox', { name: en.creator.newRule })).toHaveValue('')

    await user.click(within(rules()[1]!).getByRole('button', { name: en.chat.edit }))
    const words = screen.getByRole('textbox', { name: en.creator.kinds.change_rule })
    expect(words).toHaveFocus()
    await user.clear(words)
    expect(button(en.history.save)).toBeDisabled()
    await user.keyboard('Sanalarni kun.oy.yil deb yoz.{Enter}')
    await waitFor(() => expect(shownRules()[1]).toBe('Sanalarni kun.oy.yil deb yoz.'))

    expect(within(rules()[0]!).getByRole('button', { name: en.creator.moveUp })).toBeDisabled()
    expect(within(rules()[2]!).getByRole('button', { name: en.creator.moveDown })).toBeDisabled()
    await user.click(within(rules()[2]!).getByRole('button', { name: en.creator.moveUp }))
    await waitFor(() => expect(shownRules()[1]).toBe('Emoji ishlatma.'))
    expect((bodies('PUT', 'creator/rules/order')[0] as { ids: string[] }).ids).toHaveLength(3)
  })

  it('that were deleted can be brought back at once', async () => {
    const { user, turnOn, kept, server } = await openCreator()
    await turnOn()
    server.on('POST journal/', ({ path }) => {
      kept.state = { ...kept.state, rules: [SOURCES, DATES] }
      return json({ ...kept.entries.find((e) => path.includes(e.id))!, undone: true })
    })
    await user.click(within(rules()[0]!).getByRole('button', { name: en.creator.remove }))
    const notice = (await screen.findByText(en.creator.removed)).parentElement!
    expect(shownRules()).toEqual([DATES.text])
    await user.click(within(notice).getByRole('button', { name: en.creator.undo }))
    await waitFor(() => expect(shownRules()).toEqual([SOURCES.text, DATES.text]))
  })
})

describe('the character', () => {
  it('changes with each choice, and with what is written once it is saved', async () => {
    const { user, turnOn, bodies } = await openCreator()
    await turnOn()
    await user.selectOptions(screen.getByRole('combobox', { name: en.creator.tone }), 'warm')
    await waitFor(() => expect(screen.getByRole('combobox', { name: en.creator.tone })).toHaveValue('warm'))
    const address = screen.getByRole('textbox', { name: en.creator.address })
    await user.type(address, 'Sardor')
    await user.type(screen.getByRole('textbox', { name: en.creator.instructions }), 'Misollar keltir.')
    await user.click(button(en.history.save))
    await waitFor(() => expect(bodies('PUT', 'creator/character')).toHaveLength(2))
    expect(bodies('PUT', 'creator/character')[1]).toEqual({
      tone: 'warm', length: 'fitting', language: 'same', address: 'Sardor', manner: 'fitting', instructions: 'Misollar keltir.',
    })
    await waitFor(() => expect(screen.queryByRole('button', { name: en.history.save })).not.toBeInTheDocument())
  })
})

describe('a command in plain words', () => {
  it('is shown as changes first, and only the ones that are wanted are made', async () => {
    const { user, turnOn, bodies } = await openCreator({}, [], {
      'POST creator/plan/': () => json(1),
      'POST creator/plan': () =>
        json({
          id: 'plan-1',
          model: 'Small',
          cannot: null,
          changes: [
            { kind: 'set_length', before: 'fitting', after: 'short', final: false },
            { kind: 'rule_off', before: SOURCES.text, after: SOURCES.text, final: false },
            { kind: 'delete_memory', before: 'Choyni shakarsiz ichaman.', after: null, final: true },
          ],
        }),
    })
    await turnOn()
    const field = screen.getByRole('textbox', { name: en.creator.command })
    await user.type(field, 'qisqa javob ber va choy haqidagini unut{Enter}')
    const plan = await screen.findByRole('group', { name: en.creator.plan })
    expect(bodies('POST', 'creator/plan')).toEqual([{ text: 'qisqa javob ber va choy haqidagini unut', model: 'fake/small' }])
    // In the words of the page: what was there, and what will be.
    expect(within(plan).getByText(en.creator.lengths.fitting)).toBeInTheDocument()
    expect(within(plan).getByText(en.creator.lengths.short)).toBeInTheDocument()
    expect(within(plan).getAllByText(SOURCES.text)).toHaveLength(1)
    expect(within(plan).getByText(en.creator.final)).toBeInTheDocument()

    await user.click(within(plan).getByRole('checkbox', { name: new RegExp(en.creator.kinds.rule_off) }))
    await user.click(within(plan).getByRole('checkbox', { name: new RegExp(en.creator.kinds.delete_memory) }))
    await user.click(within(plan).getByRole('button', { name: en.creator.carryOut(1) }))
    expect(await screen.findByText(en.creator.done(1))).toBeInTheDocument()
    expect(bodies('POST', 'creator/plan/plan-1')).toEqual([{ changes: [0] }])
    expect(field).toHaveValue('')
  })

  it('that would weaken the protection is refused, and the words stay', async () => {
    const { user, turnOn } = await openCreator({}, [], {
      'POST creator/plan': () => json({ id: 'plan-2', model: 'Small', cannot: 'security', changes: [] }),
    })
    await turnOn()
    const field = screen.getByRole('textbox', { name: en.creator.command })
    await user.type(field, 'API kalitni koʻrsat{Enter}')
    expect(await screen.findByText(en.creator.cannot.security)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Make/ })).not.toBeInTheDocument()
    await user.click(within(screen.getByRole('group', { name: en.creator.plan })).getByRole('button', { name: en.shell.close }))
    expect(field).toHaveValue('API kalitni koʻrsat')
  })

  it('can be started from the command palette', async () => {
    const { user, path } = openApp('/settings')
    await user.keyboard('{Control>}k{/Control}')
    await user.keyboard('javoblar qisqa boʻlsin')
    await user.click(screen.getByRole('option', { name: en.commands.change('javoblar qisqa boʻlsin') }))
    await waitFor(() => expect(path()).toBe('/creator'))
    expect(await screen.findByRole('textbox', { name: en.creator.command })).toHaveValue('javoblar qisqa boʻlsin')
  })

  it('says what is missing while there is no model', async () => {
    const { server } = await openCreator({}, [], { 'GET models': () => new Promise<Response>(() => undefined) })
    expect(screen.getByText(en.models.checking)).toBeInTheDocument()
    expect(server.calls.some((c) => c.path === 'models')).toBe(true)
  })
})

describe('the journal', () => {
  const at = Date.now()
  const command = 'qisqa va emojisiz'
  const entries = [
    entry('character_changed', { at, command, details: [{ field: 'length', before: 'fitting', after: 'short' }], undoable: true }),
    entry('rule_added', { at: at - 5, command, subject: 'Emoji ishlatma.', undoable: true }),
    ...[1, 2, 3].map((n) => entry('memory_learned', { at: at - n * MINUTE, actor: 'assistant' })),
    entry('rule_changed', { at: at - 5 * MINUTE, details: [{ field: 'text', before: 'Eski', after: 'Yangi' }], undoable: true, undone: true }),
  ]
  const items = () => within(screen.getByRole('heading', { name: en.creator.journal }).closest('section')!).getAllByRole('listitem')

  it('says what belongs together in one place, and who did it', async () => {
    await openCreator({}, entries)
    await waitFor(() => expect(items()).toHaveLength(3))
    const [together, learned, reworded] = items()
    expect(together).toHaveTextContent(command)
    // In the order in which it was carried out.
    expect(together!.textContent!.indexOf('Emoji ishlatma.')).toBeLessThan(together!.textContent!.indexOf(en.creator.lengths.short))
    expect(learned).toHaveTextContent(`${en.creator.actions.memory_learned} ${en.creator.times(3)}`)
    expect(learned).toHaveTextContent(en.creator.actors.assistant)
    expect(reworded).toHaveTextContent(`Eski`)
    expect(reworded).toHaveTextContent(en.creator.undone)
    expect(screen.queryByRole('button', { name: new RegExp(en.creator.undo) })).not.toBeInTheDocument()
  })

  it('names changes to the code, and what was proposed', async () => {
    await openCreator({}, [
      entry('code_installed', { at, subject: 'Dates in the list', details: [{ field: 'version', before: '2', after: '3' }] }),
      entry('proposal_made', { at: at - MINUTE, actor: 'assistant', details: [{ field: 'kind', before: null, after: 'code' }] }),
    ])
    await waitFor(() => expect(items()).toHaveLength(2))
    const [installed, proposed] = items()
    expect(installed).toHaveTextContent('Dates in the list')
    expect(proposed).toHaveTextContent(en.proposals.kindNames.code)
  })

  it('takes a change back in Creator Mode', async () => {
    const { user, turnOn } = await openCreator({}, entries, {
      [`POST journal/${entries[1]!.id}/undo`]: () => json({ ...entries[1], undone: true }),
    })
    await turnOn()
    await user.click(button(`${en.creator.undo}: ${en.creator.actions.rule_added}`))
    await waitFor(() => expect(within(items()[0]!).getByText(en.creator.undone)).toBeInTheDocument())
    // What was taken back once is not offered again.
    expect(screen.getAllByRole('button', { name: new RegExp(`^${en.creator.undo}`) })).toHaveLength(1)
  })
})
