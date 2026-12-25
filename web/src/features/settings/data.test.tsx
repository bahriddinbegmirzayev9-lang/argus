import { screen, waitFor, within } from '@testing-library/react'
import type { BackupOverview } from '../../api/client'
import { openAnew } from '../../app/reload'
import en from '../../i18n/en'
import { make } from '../../i18n/formats'
import { backup, backupsWith, creatorState, failure, json } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

// A page in a test cannot be loaded anew.
vi.mock('../../app/reload', () => ({ openAnew: vi.fn() }))

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

const f = make('en')
const at = (day: number) => new Date(2026, 11, day, 9, 30).getTime()
const [NEW, OLD] = [backup({ made_at: at(23) }), backup({ made_at: at(20), reason: 'manual' })]

async function openData(overview: BackupOverview, handlers: Parameters<typeof openApp>[1] = {}, address = '/settings') {
  let kept = overview
  const app = openApp(address, {
    'GET backups': () => json(kept),
    'POST backups': () => {
      const made = backup({ made_at: Date.now(), reason: 'manual' })
      kept = { ...kept, backups: [made, ...kept.backups] }
      return json(made, 201)
    },
    'PUT backups/policy': ({ body }) => {
      kept = { ...kept, policy: body as BackupOverview['policy'] }
      return json(kept.policy)
    },
    'DELETE backups/': ({ path }) => {
      kept = { ...kept, backups: kept.backups.filter((b) => !path.endsWith(b.id)) }
      return new Response(null, { status: 204 })
    },
    ...handlers,
  })
  const panel = (await screen.findByRole('heading', { name: en.data.title })).closest('section')!
  await within(panel).findByText(kept.folder)
  return { ...app, panel: within(panel) }
}

it('makes, shows and deletes backups', async () => {
  const { user, panel, server } = await openData(backupsWith(NEW, OLD))
  expect(panel.getAllByRole('listitem')).toHaveLength(2)
  expect(panel.getAllByRole('listitem')[0]).toHaveTextContent(en.data.holds(3, 5, 2))
  await user.click(panel.getByRole('button', { name: en.data.now }))
  await waitFor(() => expect(panel.getAllByRole('listitem')).toHaveLength(3))

  await user.click(panel.getByRole('button', { name: `${en.data.remove}: ${f.complete(OLD.made_at)}` }))
  const dialog = screen.getByRole('dialog', { name: en.data.removeTitle })
  expect(dialog).toHaveTextContent(f.complete(OLD.made_at))
  await user.click(within(dialog).getByRole('button', { name: en.data.remove }))
  await waitFor(() => expect(panel.getAllByRole('listitem')).toHaveLength(2))
  expect(server.calls.some((c) => c.method === 'DELETE' && c.path === `backups/${OLD.id}`)).toBe(true)

  await user.click(panel.getByRole('switch', { name: en.data.daily }))
  await waitFor(() => expect(panel.getByRole('switch', { name: en.data.daily })).not.toBeChecked())
})

it('shows a few backups first, and says why another was not made', async () => {
  const many = Array.from({ length: 9 }, (_, i) => backup({ made_at: at(20 - i) }))
  const { user, panel } = await openData(backupsWith(...many), { 'POST backups': () => failure('too_many', 409) })
  expect(panel.getAllByRole('listitem')).toHaveLength(5)
  await user.click(panel.getByRole('button', { name: en.history.more }))
  expect(panel.getAllByRole('listitem')).toHaveLength(9)
  await user.click(panel.getByRole('button', { name: en.data.now }))
  expect(await panel.findByRole('alert')).toHaveTextContent(en.errors.too_many)
})

it('goes back to a backup only in Creator Mode, and starts the page anew afterwards', async () => {
  let until: number | null = null
  const { user, panel, server } = await openData(backupsWith(NEW, OLD), {
    'GET creator': () => json(creatorState({ until })),
    'POST creator/on': () => {
      until = Date.now() + 900_000
      return json({ token: 'token-1', until })
    },
    [`POST backups/${OLD.id}/restore`]: () => new Response(null, { status: 204 }),
  })
  await user.click(panel.getAllByRole('button', { name: en.data.restore })[1]!)
  const dialog = within(screen.getByRole('dialog', { name: en.data.restoreTitle }))
  expect(dialog.getByText(en.data.restoreText(f.complete(OLD.made_at)))).toBeInTheDocument()
  expect(dialog.getByRole('button', { name: en.data.restore })).toBeDisabled()
  await user.click(dialog.getByRole('button', { name: en.creator.turnOn }))
  await waitFor(() => expect(dialog.getByRole('button', { name: en.data.restore })).toBeEnabled())
  await user.click(dialog.getByRole('button', { name: en.data.restore }))
  await waitFor(() => expect(openAnew).toHaveBeenCalledWith('/settings?restored'))
  expect(server.calls.find((c) => c.path.endsWith('/restore'))?.headers['x-argus-creator']).toBe('token-1')
})

it('says so after the page was loaded anew', async () => {
  const { router } = await openData(backupsWith(NEW), {}, '/settings?restored')
  expect(await screen.findByText(en.data.restored)).toBeInTheDocument()
  await waitFor(() => expect(router.state.location.search).toBe(''))
})
