import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import type { FolderChoice, PermissionOverview, Permissions, StepPage } from '../../api/client'
import en from '../../i18n/en'
import { KINDS } from '../../state/permissions'
import { creatorState, entry, failure, given, json, permissionsWith, previewOf, stepOf, waitingOf } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })
const toggle = (name: string) => screen.getByRole('switch', { name })

/** What holds once everything has been given. */
const EVERYTHING: Partial<PermissionOverview> = {
  permissions: given({ autonomy: 'full', screen: true, control: true, commands: true }),
  folders: [{ path: '/home/someone', label: 'home', access: 'change', local_only: false, own: false, present: true }],
  full: 'yes',
}

/** A server that keeps permissions, and lets them grow only in Creator Mode. */
async function openSecurity(first: Partial<PermissionOverview> = {}, handlers: Parameters<typeof openApp>[1] = {}) {
  let overview = permissionsWith(first)
  let until: number | null = null
  const rights = ['advise', 'assist', 'alone', 'free', 'full']
  const more = (wanted: Permissions) =>
    (wanted.web && !overview.permissions.web) ||
    (wanted.acting && !overview.permissions.acting) ||
    rights.indexOf(wanted.autonomy) > rights.indexOf(overview.permissions.autonomy) ||
    wanted.always.some((kind) => !overview.permissions.always.includes(kind))
  const app = openApp('/security', {
    'GET permissions': () => json(overview),
    'PUT permissions': ({ body }) => {
      const wanted = body as Permissions
      if (more(wanted) && !until) return failure('creator_only', 403)
      overview = { ...overview, permissions: wanted }
      return json(overview)
    },
    'POST permissions/full': () => {
      if (!until) return failure('creator_only', 403)
      overview = permissionsWith(EVERYTHING)
      return json(overview)
    },
    'DELETE permissions/full': () => {
      overview = permissionsWith()
      return json(overview)
    },
    'GET creator': () => json(creatorState({ until })),
    'POST creator/on': () => {
      until = Date.now() + 900_000
      return json({ token: 'token-1', until })
    },
    ...handlers,
  })
  await screen.findByRole('heading', { level: 1, name: en.nav.security })
  await screen.findByRole('switch', { name: en.security.acting })
  const calls = (method: string, start: string) => app.server.calls.filter((c) => c.method === method && c.path.startsWith(start))
  return { ...app, calls }
}

describe('permissions', () => {
  it('can be taken away at once', async () => {
    const { user, calls } = await openSecurity()
    await user.click(screen.getByRole('radio', { name: en.security.levels.advise }))
    await waitFor(() => expect(screen.getByText(en.security.levelHints.advise)).toBeInTheDocument())
    await user.click(toggle(en.security.web))
    await waitFor(() => expect(toggle(en.security.web)).toHaveAttribute('aria-checked', 'false'))
    await user.selectOptions(screen.getByRole('combobox', { name: en.steps.names.run_python }), 'never')
    await waitFor(() =>
      expect(calls('PUT', 'permissions').at(-1)?.body).toEqual(
        given({ autonomy: 'advise', web: false, tools: { run_python: 'never' } }),
      ),
    )
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('are given only in Creator Mode, which is asked for on the way', async () => {
    const { user, calls } = await openSecurity({ permissions: given({ autonomy: 'assist', web: false }) })
    await user.click(toggle(en.security.web))
    // Nothing was sent: the server would only refuse it.
    expect(calls('PUT', 'permissions')).toHaveLength(0)
    const dialog = await screen.findByRole('dialog', { name: en.creator.on })
    await user.click(within(dialog).getByRole('button', { name: en.creator.turnOn }))
    await waitFor(() => expect(toggle(en.security.web)).toHaveAttribute('aria-checked', 'true'))
    expect(calls('PUT', 'permissions')).toHaveLength(1)
    expect(calls('PUT', 'permissions')[0]?.headers['x-argus-creator']).toBe('token-1')
    // From now on the mode is on.
    await user.click(screen.getByRole('radio', { name: en.security.levels.free }))
    await waitFor(() => expect(calls('PUT', 'permissions')).toHaveLength(2))
  })

  it('stay as they are when Creator Mode is not turned on', async () => {
    const { user, calls } = await openSecurity({ permissions: given({ acting: false }) })
    await user.click(toggle(en.security.acting))
    const dialog = await screen.findByRole('dialog', { name: en.creator.on })
    await user.click(within(dialog).getByRole('button', { name: en.shell.close }))
    expect(toggle(en.security.acting)).toHaveAttribute('aria-checked', 'false')
    expect(calls('PUT', 'permissions')).toHaveLength(0)
  })

  it('say why a tool is not there', async () => {
    await openSecurity({ tools: [{ name: 'run_python', effect: 'run', missing: 'no_sandbox' }] })
    expect(screen.getByText(en.security.missing.no_sandbox)).toBeInTheDocument()
  })
})

describe('full control', () => {
  it('says what it means, and is given with one button and Creator Mode', async () => {
    const { user, calls } = await openSecurity()
    const { about, leaves, states } = en.security.full
    for (const words of [about.does, about.asks, about.closed, leaves, states.no]) expect(screen.getByText(words)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: en.security.full.takeBack })).not.toBeInTheDocument()
    await user.click(button(en.security.full.give))
    const dialog = await screen.findByRole('dialog', { name: en.creator.on })
    expect(calls('POST', 'permissions/full')).toHaveLength(0)
    await user.click(within(dialog).getByRole('button', { name: en.creator.turnOn }))
    expect(await screen.findByText(states.yes)).toBeInTheDocument()
    expect(calls('POST', 'permissions/full')[0]?.headers['x-argus-creator']).toBe('token-1')
    // Everything on the page follows: the level, and the folder that is open now.
    expect(screen.getByRole('radio', { name: en.security.levels.full })).toBeChecked()
    expect(screen.getByText('/home/someone')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: en.security.full.give })).not.toBeInTheDocument()
  })

  it('is taken back at once, without Creator Mode', async () => {
    const { user, calls } = await openSecurity(EVERYTHING)
    await user.click(button(en.security.full.takeBack))
    expect(await screen.findByText(en.security.full.states.no)).toBeInTheDocument()
    expect(calls('DELETE', 'permissions/full')).toHaveLength(1)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('can be completed and taken back when a part of it is there', async () => {
    await openSecurity({ permissions: given({ autonomy: 'full' }), full: 'partly' })
    expect(screen.getByText(en.security.full.states.partly)).toBeInTheDocument()
    expect(button(en.security.full.complete)).toBeEnabled()
    expect(button(en.security.full.takeBack)).toBeEnabled()
  })
})

describe('what is allowed for good', () => {
  const { always, levels, levelHints } = en.security
  const level = (name: string) => screen.getByRole('radio', { name })
  const full = given({ autonomy: 'full', screen: true, control: true, commands: true })

  it('is the last of the levels, and none of the others is called that', async () => {
    await openSecurity()
    const choice = screen.getByRole('group', { name: en.security.autonomy })
    const names = [levels.advise, levels.assist, levels.alone, levels.free, levels.full, levels.always]
    expect(within(choice).getAllByRole('radio').map((radio) => (radio as HTMLInputElement).labels![0]!.textContent)).toEqual(names)
    // Without full control nothing of it counts, so it is not offered.
    expect(screen.queryByRole('group', { name: always.title })).not.toBeInTheDocument()
  })

  it('covers everything after one more question and in Creator Mode, and is taken back at once', async () => {
    const { user, calls } = await openSecurity(EVERYTHING)
    await user.click(level(levels.always))
    const sure = await screen.findByRole('dialog', { name: always.sure.title })
    for (const kind of KINDS) expect(sure).toHaveTextContent(always.kinds[kind].name)
    expect(sure).toHaveTextContent(always.stays)
    expect(level(levels.full)).toBeChecked()
    await user.click(within(sure).getByRole('button', { name: always.sure.action }))
    const mode = await screen.findByRole('dialog', { name: en.creator.on })
    expect(calls('PUT', 'permissions')).toHaveLength(0)
    await user.click(within(mode).getByRole('button', { name: en.creator.turnOn }))
    await waitFor(() => expect(level(levels.always)).toBeChecked())
    expect(calls('PUT', 'permissions')[0]).toMatchObject({ body: { ...full, always: [...KINDS] }, headers: { 'x-argus-creator': 'token-1' } })
    expect(screen.getByText(levelHints.always)).toBeInTheDocument()
    // One kind less, and the level says that something is asked about again.
    await user.click(toggle(always.kinds.erase.name))
    await waitFor(() => expect(level(levels.full)).toBeChecked())
    expect(calls('PUT', 'permissions')[1]?.body).toEqual({ ...full, always: KINDS.filter((kind) => kind !== 'erase') })
    expect(screen.getByText(levelHints.some)).toBeInTheDocument()
    // Another level begins without any of it.
    await user.click(level(levels.free))
    await waitFor(() => expect(screen.queryByRole('group', { name: always.title })).not.toBeInTheDocument())
    expect(calls('PUT', 'permissions')[2]?.body).toEqual({ ...full, autonomy: 'free' })
  })

  it('can be given for one kind of thing alone, which the page about full control then says', async () => {
    const { user, calls } = await openSecurity(EVERYTHING)
    expect(screen.getByText(levelHints.full)).toBeInTheDocument()
    await user.click(toggle(always.kinds.commands.name))
    await user.click(within(await screen.findByRole('dialog', { name: en.creator.on })).getByRole('button', { name: en.creator.turnOn }))
    await waitFor(() => expect(toggle(always.kinds.commands.name)).toHaveAttribute('aria-checked', 'true'))
    expect(calls('PUT', 'permissions')[0]?.body).toEqual({ ...full, always: ['commands'] })
    expect(screen.getByText(en.security.full.allowed('commands that change something'))).toBeInTheDocument()
    expect(screen.getByText(en.desktop.alwaysHints.commands)).toBeInTheDocument()
    expect(screen.getByText(en.desktop.fullHints.control)).toBeInTheDocument()
  })

  it('stays as it is when the question is not answered with yes', async () => {
    const { user, calls } = await openSecurity(EVERYTHING)
    await user.click(level(levels.always))
    await user.click(within(await screen.findByRole('dialog', { name: always.sure.title })).getByRole('button', { name: en.chat.cancel }))
    expect(level(levels.full)).toBeChecked()
    expect(calls('PUT', 'permissions')).toHaveLength(0)
  })
})

describe('folders', () => {
  const HOME = '/home/someone'
  const around = (path: string | null): FolderChoice => ({
    path: path ?? HOME,
    parent: path === null || path === HOME ? null : path.slice(0, path.lastIndexOf('/')),
    // Only names, as the server gives them.
    folders: path === `${HOME}/Hujjatlar` ? [] : ['Hujjatlar'],
    allowed: path !== null && path !== HOME,
  })

  it('are opened one by one, and the user has to say who may read them', async () => {
    const opened = { path: `${HOME}/Hujjatlar`, label: 'Hujjatlar', access: 'read', local_only: true, own: false, present: true } as const
    const { user, calls } = await openSecurity({}, {
      'GET folders/choose': ({ path }) => json(around(new URLSearchParams(path.split('?')[1]).get('path'))),
      'POST folders': () => json(permissionsWith({ folders: [opened] }), 201),
    })
    await user.click(button(en.security.openFolder))
    const dialog = await screen.findByRole('dialog', { name: en.security.openFolder })
    expect(await within(dialog).findByText(en.security.notThis)).toBeInTheDocument()
    await user.click(await within(dialog).findByRole('button', { name: 'Hujjatlar' }))
    expect(await within(dialog).findByText(en.security.noFolders)).toBeInTheDocument()
    const open = within(dialog).getByRole('button', { name: en.security.open })
    // Who may read it has no answer beforehand.
    expect(open).toBeDisabled()
    await user.click(within(dialog).getByRole('radio', { name: en.security.localModels }))
    await user.click(open)
    const mode = await screen.findByRole('dialog', { name: en.creator.on })
    expect(calls('POST', 'folders')).toHaveLength(0)
    await user.click(within(mode).getByRole('button', { name: en.creator.turnOn }))
    await waitFor(() =>
      expect(calls('POST', 'folders')[0]?.body).toEqual({ path: `${HOME}/Hujjatlar`, access: 'read', local_only: true }),
    )
  })

  it('can be closed at once, and lose rights at once', async () => {
    const folder = { path: `${HOME}/Rasmlar`, label: 'Rasmlar', access: 'change', local_only: false, own: false, present: false } as const
    const { user, calls } = await openSecurity({ folders: [folder] }, {
      'PATCH folders': () => json(permissionsWith()),
      'DELETE folders': () => json(permissionsWith()),
    })
    expect(screen.getByText(en.security.gone)).toBeInTheDocument()
    await user.selectOptions(screen.getByRole('combobox', { name: `Rasmlar: ${en.security.rights}` }), 'read')
    await user.selectOptions(screen.getByRole('combobox', { name: `Rasmlar: ${en.security.readers}` }), 'local')
    await waitFor(() => expect(calls('PATCH', 'folders')).toHaveLength(2))
    expect(calls('PATCH', 'folders').map((c) => c.body)).toEqual([
      { access: 'read', local_only: false },
      { access: 'change', local_only: true },
    ])
    expect(calls('PATCH', 'folders')[0]?.path).toBe(`folders?path=${encodeURIComponent(folder.path)}`)
    await user.click(button(`${en.security.close}: Rasmlar`))
    await waitFor(() => expect(calls('DELETE', 'folders')).toHaveLength(1))
  })
})

describe('what is asked and what was done', () => {
  it('can be decided here', async () => {
    const step = stepOf({
      tool: 'open_page', about: 'example.org', status: 'asking', reasons: ['address'], preview: previewOf({ address: 'https://example.org/x' }),
    })
    let asked = [waitingOf(step, 'Narxlar')]
    const { calls } = await openSecurity({}, {
      'GET waiting': () => json(asked),
      'POST steps/': () => {
        asked = []
        return json(undefined, 204)
      },
    })
    expect(await screen.findByText('https://example.org/x')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Narxlar' })).toBeInTheDocument()
    await waitFor(() => expect(button(en.approval.once)).not.toHaveAttribute('aria-disabled'), { timeout: 2000 })
    fireEvent.click(button(en.approval.once))
    await waitFor(() => expect(calls('POST', `steps/${step.id}/decide`)).toHaveLength(1))
    await waitFor(() => expect(screen.queryByText('https://example.org/x')).not.toBeInTheDocument())
  })

  it('is a record that can be read further back, and in full', async () => {
    const conversation = { id: 'c1', title: 'Hisobot' }
    const wrote = { step: stepOf({ tool: 'write_file', about: 'a.txt' }), conversation }
    const older = { step: stepOf({ tool: 'move_files', about: 'b.txt' }), conversation }
    const looked = { step: stepOf({ tool: 'read_file', about: 'c.txt' }), conversation }
    const { user } = await openSecurity({}, {
      'GET steps': ({ path }) => {
        const asked = new URLSearchParams(path.split('?')[1])
        if (asked.get('before')) return json({ steps: [older], next: null } satisfies StepPage)
        return json({ steps: asked.get('everything') ? [looked, wrote] : [wrote], next: '7' } satisfies StepPage)
      },
    })
    expect(await screen.findByText('a.txt')).toBeInTheDocument()
    await user.click(button(en.security.older))
    expect(await screen.findByText('b.txt')).toBeInTheDocument()
    expect(screen.queryByText('c.txt')).not.toBeInTheDocument()
    await user.click(toggle(en.security.everything))
    expect(await screen.findByText('c.txt')).toBeInTheDocument()
    expect(screen.queryByText('b.txt')).not.toBeInTheDocument()
  })
})

it('shows in the journal what was allowed and what became of files', async () => {
  openApp('/creator', {
    'GET journal': () =>
      json({
        entries: [
          entry('permissions_changed', { details: [{ field: 'autonomy', before: 'free', after: 'assist' }, { field: 'run_python', before: 'allow', after: 'never' }, { field: 'always_erase', before: 'ask', after: 'allow' }] }),
          entry('folder_opened', { subject: '~/Hujjatlar', details: [{ field: 'access', before: null, after: 'read' }] }),
          entry('step_allowed', { actor: 'user', subject: 'delete_files', details: [{ field: 'decision', before: null, after: 'once' }] }),
          entry('files_changed', { actor: 'assistant', details: [{ field: 'made', before: null, after: '~/a.txt' }] }),
        ],
        next: null,
      }),
  })
  const journal = (await screen.findByRole('heading', { name: en.creator.journal })).closest('section')!
  await waitFor(() => expect(journal).toHaveTextContent(en.creator.actions.permissions_changed))
  expect(journal).toHaveTextContent(`${en.creator.fields.autonomy}: ${en.security.levels.free} ${en.security.levels.assist}`)
  expect(journal).toHaveTextContent(`${en.steps.names.run_python}: ${en.security.settings.allow} ${en.security.settings.never}`)
  expect(journal).toHaveTextContent(`${en.security.always.kinds.erase.name}: ${en.security.settings.ask} ${en.security.settings.allow}`)
  expect(journal).toHaveTextContent('~/Hujjatlar')
  expect(journal).toHaveTextContent(`${en.creator.fields.access}: ${en.security.accesses.read}`)
  expect(journal).toHaveTextContent(`${en.steps.names.delete_files}${en.creator.fields.decision}: ${en.approval.once}`)
  expect(journal).toHaveTextContent(`${en.steps.change.made}: ~/a.txt`)
})

it('tells on every page when a conversation elsewhere waits for the user', async () => {
  const run = {
    id: 'r1', conversation_id: 'c9', title: 'Narxlar', model: 'fake/small', phase: 'asking', started_at: Date.now(), plan: [],
    step: stepOf({ status: 'asking' }),
  }
  let runs = [run]
  const { server, user, path } = openApp('/settings', { 'GET runs': () => json(runs) })
  const link = await screen.findByRole('link', { name: en.approval.elsewhere('Narxlar') })
  runs = []
  act(() => void server.on('GET runs', () => json([])))
  await user.click(link)
  await waitFor(() => expect(path()).toBe('/c/c9'))
})
