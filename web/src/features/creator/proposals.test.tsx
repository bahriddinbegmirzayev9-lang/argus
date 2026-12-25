import { screen, waitFor, within } from '@testing-library/react'
import type { Observation, Proposal } from '../../api/client'
import en from '../../i18n/en'
import { NEW, useDrafts } from '../../chat/drafts'
import { conversation, creatorState, failure, json } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

/** What was sent there. */
const sent = (server: ReturnType<typeof openApp>['server'], wanted: string) =>
  server.calls.filter(({ method, path }) => `${method} ${path}` === wanted)
const words = en.proposals
const seen: Observation = {
  id: 'failed:read_file:not_found',
  kind: 'failed',
  tool: 'read_file',
  error: 'not_found',
  skill: null,
  skill_id: null,
  times: 4,
  first_at: 1_000,
  last_at: 2_000,
  cases: [
    { conversation: { id: 'aa00000000000001', title: 'Expenses' }, at: 2_000, about: 'work/a.csv' },
    { conversation: { id: 'aa00000000000001', title: 'Expenses' }, at: 1_000, about: 'work/b.csv' },
  ],
}
const proposal = (values: Partial<Proposal> = {}): Proposal => ({
  id: 'bb00000000000001',
  kind: 'rule',
  text: 'List the folder before you read a file.',
  reason: 'The names were guessed.',
  observation: { ...seen, cases: [] },
  model: 'Small',
  made_at: 3_000,
  ...values,
})
const panel = async () => within((await screen.findByRole('heading', { name: words.title })).closest('section')!)
const sentence = words.seen.failed(en.steps.names.read_file, 4)
const on = () => json(creatorState({ until: Date.now() + 600_000 }))

describe('what could work better', () => {
  it('says so when nothing has stood out, and the section is not marked', async () => {
    openApp('/creator')
    expect(await (await panel()).findByText(words.none)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: en.nav.creator })).not.toHaveAttribute('data-asks')
  })

  it('shows what stood out, and asks a model only when it is told to', async () => {
    let made: Proposal[] = []
    const { user, server } = openApp('/creator', {
      'GET proposals': () => json({ observations: made.length ? [] : [seen], proposals: made }),
      'POST proposals': () => {
        made = [proposal()]
        return json(made[0])
      },
    })
    const here = await panel()
    expect(await here.findByRole('heading', { name: sentence })).toBeInTheDocument()
    expect(here.getAllByRole('link', { name: 'Expenses' })).toHaveLength(1)
    expect(await screen.findByRole('link', { name: `${en.nav.creator}, ${words.title}` })).toHaveAttribute('data-asks')
    expect(sent(server, 'POST proposals')).toHaveLength(0)
    await user.click(here.getByRole('button', { name: words.ask }))
    expect(await here.findByRole('textbox', { name: words.text })).toHaveValue(proposal().text)
    expect(here.getByText(proposal().reason)).toBeInTheDocument()
    expect(sent(server, 'POST proposals')[0]?.body).toEqual({ observation: seen.id, model: 'fake/small', language: 'en' })
  })

  it('says why nothing should change', async () => {
    let settled = false
    const { user } = openApp('/creator', {
      'GET proposals': () => json({ observations: settled ? [] : [seen], proposals: [] }),
      'POST proposals': () => {
        settled = true
        return json(proposal({ kind: 'nothing', text: '', reason: 'These files were deleted.' }))
      },
    })
    const here = await panel()
    await user.click(await here.findByRole('button', { name: words.ask }))
    expect(await here.findByText(/These files were deleted/)).toHaveTextContent(words.nothing)
    await user.click(here.getByRole('button', { name: en.shell.close }))
    expect(here.getByText(words.none)).toBeInTheDocument()
  })

  it('adds a rule in the words of the user', async () => {
    let left = [proposal()]
    const { user, server } = openApp('/creator', {
      'GET creator': on,
      'GET proposals': () => json({ observations: [], proposals: left }),
      'POST proposals/': () => {
        left = []
        return json(proposal())
      },
    })
    const here = await panel()
    const field = await here.findByRole('textbox', { name: words.text })
    await user.clear(field)
    await user.type(field, 'Look into the folder first.')
    await user.click(here.getByRole('button', { name: words.accept.rule }))
    await waitFor(() => expect(sent(server, 'POST proposals/bb00000000000001/accept')[0]?.body).toEqual({ text: 'Look into the folder first.' }))
    expect(await here.findByText(words.none)).toBeInTheDocument()
  })

  it('goes on with what was wanted once Creator Mode is on', async () => {
    let left = [proposal()]
    let until: number | null = null
    const { user, server } = openApp('/creator', {
      'GET creator': () => json(creatorState({ until })),
      'GET proposals': () => json({ observations: [], proposals: left }),
      'POST creator/on': () => {
        until = Date.now() + 600_000
        return json({ token: 'a-token', until })
      },
      'POST proposals/': () => {
        left = []
        return json(proposal())
      },
    })
    const here = await panel()
    await user.click(await here.findByRole('button', { name: words.accept.rule }))
    const dialog = await screen.findByRole('dialog', { name: en.creator.on })
    // A form within a form would load the page anew.
    expect(dialog.querySelector('form')?.parentElement?.closest('form')).toBeNull()
    await user.click(within(dialog).getByRole('button', { name: en.creator.turnOn }))
    expect(await here.findByText(words.none)).toBeInTheDocument()
    expect(sent(server, 'POST proposals/bb00000000000001/accept')).toHaveLength(1)
  })

  it('needs Creator Mode to accept, but not to refuse', async () => {
    let left = [proposal()]
    const { user, server } = openApp('/creator', {
      'GET proposals': () => json({ observations: [], proposals: left }),
      'POST proposals/bb00000000000001/decline': () => {
        left = []
        return new Response(null, { status: 204 })
      },
    })
    const here = await panel()
    await user.click(await here.findByRole('button', { name: words.accept.rule }))
    const dialog = await screen.findByRole('dialog', { name: en.creator.on })
    expect(within(dialog).getByText(words.mode)).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(sent(server, 'POST proposals/bb00000000000001/accept')).toHaveLength(0)
    await user.click(here.getByRole('button', { name: words.refuse }))
    expect(await here.findByText(words.none)).toBeInTheDocument()
  })

  it('has a skill written in a conversation', async () => {
    const { user, router } = openApp('/creator', {
      'GET creator': on,
      'GET proposals': () => json({ observations: [], proposals: [proposal({ kind: 'skill', text: 'Reads tables.' })] }),
      'POST proposals/': () => json(proposal()),
    })
    await user.click(await (await panel()).findByRole('button', { name: words.accept.skill }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
    expect(useDrafts.getState().drafts[NEW]?.text).toBe(words.skillText('Reads tables.'))
  })

  it('begins a change to the code before the proposal is gone', async () => {
    let ready = false
    const { user, server, router } = openApp('/creator', {
      'GET creator': on,
      'GET proposals': () => json({ observations: [], proposals: [proposal({ kind: 'code', text: 'Suggest similar names.' })] }),
      'POST code': () =>
        ready ? json(conversation([], { id: 'cc00000000000001', change_id: 'c0de000000000001' })) : failure('tools_missing', 409),
      'POST proposals/': () => json(proposal()),
    })
    const here = await panel()
    await user.click(await here.findByRole('button', { name: words.accept.code }))
    expect(await here.findByText(en.errors.tools_missing)).toBeInTheDocument()
    expect(sent(server, 'POST proposals/bb00000000000001/accept')).toHaveLength(0)
    ready = true
    await user.click(here.getByRole('button', { name: words.accept.code }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/c/cc00000000000001'))
    expect(sent(server, 'POST proposals/bb00000000000001/accept')).toHaveLength(1)
  })
})
