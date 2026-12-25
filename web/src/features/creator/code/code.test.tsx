import { act, screen, waitFor, within } from '@testing-library/react'
import type { CodeCheck, CodeVersion } from '../../../api/client'
import { useDrafts } from '../../../chat/drafts'
import en from '../../../i18n/en'
import { useServer } from '../../../state/server'
import { answer, changeWith, codeWith, conversation, creatorState, json, message, statusWith } from '../../../testing/fakeServer'
import { forgetEverything, openApp } from '../../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

/** What was sent there. */
const sent = (server: ReturnType<typeof openApp>['server'], wanted: string) =>
  server.calls.filter(({ method, path }) => `${method} ${path}` === wanted)
const words = en.code
const PATH = '/creator/code/c0de000000000001'
const check = (name: CodeCheck['name'], values: Partial<CodeCheck> = {}): CodeCheck => ({
  name, passed: true, seconds: 3, tests: null, output: '', ...values,
})
const fine = [check('style'), check('types'), check('web_tests', { tests: 400 }), check('build')]
const version = (number: number, values: Partial<CodeVersion> = {}): CodeVersion => ({ number, title: '', at: number * 1000, change_id: null, stayed: true, ...values })
const on = () => json(creatorState({ until: Date.now() + 600_000 }))
const panel = async () => within((await screen.findByRole('heading', { name: words.title })).closest('section')!)
const nothing = () => new Response(null, { status: 204 })

describe('the code of the assistant itself', () => {
  it('is changed by a wish, in a conversation of its own', async () => {
    const { user, server, router } = openApp('/creator', {
      'GET creator': on,
      'GET code': () => json(codeWith()),
      'POST code': () => json(conversation([], { id: 'cc00000000000001', change_id: 'c0de000000000001' })),
    })
    const here = await panel()
    expect(await here.findByText(words.noVersions)).toBeInTheDocument()
    await user.type(here.getByRole('textbox', { name: words.wish }), 'Show dates{Enter}')
    await waitFor(() => expect(router.state.location.pathname).toBe('/c/cc00000000000001'))
    expect(sent(server, 'POST code')[0]?.body).toEqual({ wish: 'Show dates', model: 'fake/small' })
  })

  it('cannot be changed where nothing can be tested', async () => {
    openApp('/creator', { 'GET code': () => json(codeWith({ missing: ['sandbox', 'node'] })) })
    const here = await panel()
    expect(await here.findByText(words.needs.sandbox)).toBeInTheDocument()
    expect(here.queryByRole('textbox')).not.toBeInTheDocument()
  })

  it('takes a wish that was meant for the command field', async () => {
    const { user } = openApp('/creator', {
      'GET creator': on,
      'POST creator/plan': () => json({ id: 'dd00000000000001', changes: [], cannot: 'code' }),
    })
    const field = await screen.findByRole('textbox', { name: en.creator.command })
    await user.type(field, 'Make the letters larger{Enter}')
    await user.click(await screen.findByRole('button', { name: words.asWish }))
    expect(await (await panel()).findByRole('textbox', { name: words.wish })).toHaveValue('Make the letters larger')
  })

  it('has versions, and goes back to one of them after a question', async () => {
    const { user, server } = openApp('/creator', {
      'GET creator': on,
      'GET code': () =>
        json(codeWith({ current: 2, versions: [
          version(3, { title: 'Broken', change_id: 'c0de000000000002', stayed: false }),
          version(2, { title: 'Dates', change_id: 'c0de000000000001' }),
          version(1),
        ] })),
      'POST code/versions/1': nothing,
    })
    const here = await panel()
    expect(await here.findByText(words.version(2))).toBeInTheDocument()
    // Of the one that did not stay, the list says so.
    expect(here.getByText(new RegExp(words.notStayed))).toBeInTheDocument()
    const back = here.getAllByRole('button', { name: words.goBack })
    expect(back).toHaveLength(2)
    await user.click(back[1]!)
    const dialog = await screen.findByRole('dialog', { name: words.goBackTitle(1) })
    expect(sent(server, 'POST code/versions/1')).toHaveLength(0)
    await user.click(within(dialog).getByRole('button', { name: words.goBack }))
    expect(await screen.findByText(words.page.installing)).toBeInTheDocument()
    expect(sent(server, 'POST code/versions/1')).toHaveLength(1)
  })
})

describe('a change to the code', () => {
  it('is installed only after all tests, with exactly the files on the page', async () => {
    let change = changeWith()
    const { user, server } = openApp(PATH, {
      'GET creator': on,
      'GET code': () => json(codeWith({ changes: [change] })),
      'GET code/c0de000000000001/file': () => json({ lines: [{ kind: 'gone', text: 'old' }, { kind: 'new', text: 'date' }], hidden: 0 }),
      'POST code/c0de000000000001/check': () => {
        change = { ...change, checks: fine, mark: 'm2' }
        return json(change)
      },
      'POST code/c0de000000000001/install': nothing,
    })
    expect(await screen.findByRole('heading', { name: change.wish })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: words.page.install })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: words.page.check }))
    await waitFor(() => expect(screen.getByRole('button', { name: words.page.install })).toBeEnabled())
    expect(screen.getByText(words.page.names.web_tests).closest('li')).toHaveTextContent(words.page.tests(400))
    // It says what has not been looked at yet.
    await user.click(screen.getByRole('button', { name: words.page.install }))
    const first = within(await screen.findByRole('dialog', { name: words.page.installTitle }))
    expect(first.getByText(words.page.unseen(1))).toBeInTheDocument()
    await user.click(first.getByRole('button', { name: en.chat.cancel }))
    await user.click(screen.getByRole('button', { name: /Row\.tsx/ }))
    expect(await screen.findByText(/\+ date/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: words.page.install }))
    const dialog = await screen.findByRole('dialog', { name: words.page.installTitle })
    expect(within(dialog).queryByText(words.page.unseen(1))).not.toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: words.page.install }))
    await waitFor(() => expect(sent(server, 'POST code/c0de000000000001/install')[0]?.body).toEqual({ mark: 'm2' }))
    expect((await screen.findAllByText(words.page.installing)).length).toBeGreaterThan(0)
  })

  it('shows how far the tests are while they run', async () => {
    let change = changeWith()
    let finish = () => {}
    const { user } = openApp(PATH, {
      'GET code': () => json(codeWith({ changes: [change] })),
      'POST code/c0de000000000001/check': () => {
        change = { ...change, checking: fine.slice(0, 1) }
        return new Promise<Response>((done) => {
          finish = () => {
            change = { ...change, checking: null, checks: fine }
            done(json(change))
          }
        })
      },
    })
    await user.click(await screen.findByRole('button', { name: words.page.check }))
    expect(await screen.findByText(words.page.checking)).toBeInTheDocument()
    expect(screen.getByText(words.states.checking)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: words.page.install })).toBeDisabled()
    finish()
    await waitFor(() => expect(screen.getByRole('button', { name: words.page.install })).toBeEnabled())
    expect(screen.queryByText(words.page.checking)).not.toBeInTheDocument()
  })

  it('shows what stands out and what went wrong', async () => {
    const file = { ...changeWith().files[0]!, path: 'server/src/argus/services.py', part: 'server' as const, close: true, signs: ['internet' as const] }
    openApp(PATH, {
      'GET code': () => json(codeWith({ changes: [changeWith({ files: [file], checks: [check('types', { passed: false, output: 'Line 7' })] })] })),
    })
    expect(await screen.findByText(/An important part of Argus/)).toHaveTextContent(words.page.stands(words.page.signs.internet))
    expect(screen.getByText('Line 7')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: words.page.install })).toBeDisabled()
    expect(screen.getByText(words.states.failed)).toBeInTheDocument()
  })

  it('is given back to be repaired when it did not stay in use', async () => {
    const { user, router } = openApp(PATH, {
      'GET code': () => json(codeWith({ changes: [changeWith({ checks: fine, trouble: 'crashed', said: 'NameError: x' })] })),
      'GET conversations/aa00000000000001': () => json(conversation([], { id: 'aa00000000000001' })),
    })
    expect(await screen.findByText('NameError: x')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: words.page.repair }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/c/aa00000000000001'))
    expect(useDrafts.getState().drafts['aa00000000000001']?.text).toContain('NameError: x')
  })

  it('follows the program when that has changed, and can be thrown away', async () => {
    let changes = [changeWith({ checks: fine, outdated: true })]
    const { user, server, router } = openApp(PATH, {
      'GET creator': on,
      'GET code': () => json(codeWith({ changes })),
      'POST code/c0de000000000001/refresh': () => {
        changes = [changeWith()]
        return json(changes[0])
      },
      'DELETE code/c0de000000000001': () => {
        changes = []
        return nothing()
      },
    })
    await user.click(await screen.findByRole('button', { name: words.page.refresh }))
    await waitFor(() => expect(screen.queryByRole('button', { name: words.page.refresh })).not.toBeInTheDocument())
    await user.click(screen.getByRole('button', { name: words.page.drop }))
    await user.click(within(await screen.findByRole('dialog', { name: words.page.dropTitle })).getByRole('button', { name: words.page.drop }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/creator'))
    expect(sent(server, 'DELETE code/c0de000000000001')).toHaveLength(1)
  })

  it('says so when it is not there', async () => {
    openApp(PATH)
    expect(await screen.findByText(words.page.missing)).toBeInTheDocument()
  })

  it('is shown below the answer about it', async () => {
    const question = message({ content: 'Show dates' })
    openApp('/c/aa00000000000001', {
      'GET conversations/aa00000000000001': () =>
        json(conversation([question, answer({ content: 'Done.', parent_id: question.id })], { id: 'aa00000000000001', change_id: 'c0de000000000001' })),
      'GET code': () => json(codeWith({ changes: [changeWith({ checks: fine })] })),
    })
    expect(await screen.findByText(words.card)).toBeInTheDocument()
    expect(screen.getByText(`${words.states.ready}, ${words.files(1)}`)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: words.look })).toHaveAttribute('href', PATH)
  })
})

describe('a version on trial', () => {
  const trial = { number: 3, title: 'Dates', until: Date.now() + 170_000 }

  it('is asked about on every page, and stays when it works', async () => {
    let now: typeof trial | null = trial
    const { user, server } = openApp('/memory', {
      'GET status': () => json(statusWith({ trial: now })),
      'POST code/keep': () => {
        now = null
        return nothing()
      },
    })
    const bar = await screen.findByRole('region', { name: words.trial.title(3) })
    await user.click(within(bar).getByRole('button', { name: words.trial.keep }))
    expect(await screen.findByText(words.trial.kept)).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: words.trial.title(3) })).not.toBeInTheDocument()
    expect(sent(server, 'POST code/keep')).toHaveLength(1)
  })

  it('is not offered to be installed again', async () => {
    const change = changeWith({ on_trial: true, checks: fine })
    openApp(PATH, {
      'GET status': () => json(statusWith({ trial })),
      'GET code': () => json(codeWith({ changes: [change], trial })),
    })
    expect(await screen.findByText(words.states.trial)).toBeInTheDocument()
    for (const name of [words.page.install, words.page.check, words.page.drop, words.page.refresh]) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument()
    }
  })

  it('is spoken of after the page had to be loaded again', async () => {
    sessionStorage.setItem('zehn.went-back', 'yes')
    openApp('/memory', { 'GET status': () => json(statusWith()) })
    expect(await screen.findByText(words.trial.wentBack)).toBeInTheDocument()
    expect(sessionStorage.getItem('zehn.went-back')).toBeNull()
  })

  it('is noticed when it has gone by itself', async () => {
    let now: typeof trial | null = trial
    openApp('/memory', { 'GET status': () => json(statusWith({ trial: now })) })
    await screen.findByRole('region', { name: words.trial.title(3) })
    now = null
    act(() => useServer.setState({ online: false }))
    act(() => useServer.setState({ online: true }))
    expect(await screen.findByText(words.trial.wentBack)).toBeInTheDocument()
  })
})
