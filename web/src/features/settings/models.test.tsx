import { screen, waitFor, within } from '@testing-library/react'
import type { ActiveRun, ModelOverview, ServerStatus } from '../../api/client'
import { ADD_KEY } from '../../app/product'
import en from '../../i18n/en'
import { failure, json, MODELS, stepOf } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

const PATH = '/home/kimdir/argus/.env'
const status = (values: Partial<ServerStatus> = {}): ServerStatus => ({
  name: 'Argus', version: '0.2.0', started_at: Date.now() - 65_000, database_bytes: 1024, file_bytes: 1024,
  conversations: 3, env_exposed: false, env_path: PATH, trial: null, ...values,
})
const deepseek = { ...MODELS.providers[0]!, id: 'deepseek', label: 'DeepSeek' }
const withoutKey: ModelOverview = { ...MODELS, providers: [{ ...deepseek, error: 'no_key', models: [] }, ...MODELS.providers] }
const panel = () => screen.getByRole('heading', { name: en.models.title }).closest('section')!

describe('model settings', () => {
  it('explain where the key goes, and have no field for it', async () => {
    openApp('/settings', { 'GET models': () => json(withoutKey), 'GET status': () => json(status()) })
    expect(await screen.findByText(en.models.addKey)).toBeInTheDocument()
    expect(within(panel()).getByText(ADD_KEY)).toBeInTheDocument()
    expect(within(panel()).getByText(PATH)).toBeInTheDocument()
    expect(within(panel()).getByText(en.errors.no_key)).toBeInTheDocument()
    expect(within(panel()).queryByRole('textbox')).not.toBeInTheDocument()
    expect(document.querySelector('input[type="password"]')).toBeNull()
  })

  it('warn when others can read the key', async () => {
    openApp('/settings', { 'GET models': () => json(withoutKey), 'GET status': () => json(status({ env_exposed: true })) })
    expect(await screen.findByText(`chmod 600 ${PATH}`)).toBeInTheDocument()
  })

  it('check a connection and show the balance', async () => {
    const ready = { ...MODELS, providers: [deepseek] }
    const { user, server } = openApp('/settings', { 'GET models': () => json(withoutKey), 'GET status': () => json(status()) })
    await screen.findByText(en.models.addKey)
    server.on('POST providers/deepseek/check', () =>
      json({ provider: deepseek, balance: [{ currency: 'USD', total: '4.20' }] }),
    )
    server.on('GET models', () => json(ready))
    await user.click(screen.getAllByRole('button', { name: en.models.check })[0]!)
    expect(await screen.findByText(`${en.models.works}. ${en.models.count(2)}. ${en.models.balance('4.20 USD')}`)).toBeInTheDocument()
    expect(screen.queryByText(en.models.addKey)).not.toBeInTheDocument()
  })
})

describe('the command center', () => {
  it('shows running answers with a way to stop each', async () => {
    const run: ActiveRun = {
      id: 'r1', conversation_id: 'c1', title: 'Uzoq javob', model: 'fake/small', phase: 'writing', started_at: Date.now() - 3000, plan: [], step: null,
    }
    const { user, server } = openApp('/command-center', {
      'GET runs': () => json([run]),
      'GET status': () => json(status()),
      'POST runs/r1/stop': () => json(true),
    })
    expect(await screen.findByRole('link', { name: 'Uzoq javob' })).toHaveAttribute('href', '/c/c1')
    expect(await screen.findByText(`Small, ${en.states.answering}`)).toBeInTheDocument()
    server.on('GET runs', () => json([]))
    await user.click(screen.getByRole('button', { name: `${en.chat.stop}: Uzoq javob` }))
    expect(await screen.findByText(en.center.answersNone)).toBeInTheDocument()
    expect(server.calls.some((c) => c.path === 'runs/r1/stop')).toBe(true)
  })

  it('shows the plan and the step of a task, and what was done lately', async () => {
    const run: ActiveRun = {
      id: 'r1', conversation_id: 'c1', title: 'Uzoq ish', model: 'fake/small', phase: 'acting', started_at: Date.now(),
      plan: [{ text: 'Narxlarni topish', state: 'doing' }], step: stepOf({ tool: 'search_web', about: 'narxlar', status: 'running' }),
    }
    const wrote = stepOf({ tool: 'write_file', about: 'narxlar.txt', checked: true })
    openApp('/command-center', {
      'GET runs': () => json([run]),
      'GET status': () => json(status()),
      'GET steps': () => json({ steps: [{ step: wrote, conversation: { id: 'c1', title: 'Uzoq ish' } }], next: null }),
    })
    expect(await screen.findByText(`Small, ${en.states.executing}`)).toBeInTheDocument()
    expect(screen.getByText('Narxlarni topish')).toBeInTheDocument()
    expect(screen.getByText('narxlar')).toBeInTheDocument()
    const latest = (await screen.findByText('narxlar.txt')).closest('li')
    expect(latest).toHaveTextContent(en.steps.checked)
  })

  it('shows only what providers and the server have counted', async () => {
    openApp('/command-center', {
      'GET models': () => json(withoutKey),
      'GET status': () => json(status()),
      'GET usage': () => json({
        since: 0,
        models: [{ provider: 'fake', model: 'small', requests: 12, failed: 1, input: 34_500, output: 1200, reasoning: 0, cached: 30_000, uncounted: 1 }],
        failures: [{ at: Date.now(), provider: 'fake', model: 'small', code: 'timeout', conversation_id: 'c9' }],
      }),
    })
    expect(await screen.findByText('34,500')).toBeInTheDocument()
    expect(screen.getByText(en.center.fromCache('30,000'))).toBeInTheDocument()
    expect(screen.getByText(en.center.uncounted(1))).toBeInTheDocument()
    expect(screen.getByText(en.errors.timeout).closest('li')).toHaveTextContent('Small')
    expect(await screen.findByText('2 KB')).toBeInTheDocument()
    const connections = screen.getByRole('heading', { name: en.center.models }).closest('section')!
    expect(within(connections).getByText(en.errors.no_key)).toBeInTheDocument()
    expect(within(connections).getByRole('link', { name: en.models.manage })).toBeInTheDocument()
  })

  it('invents nothing while the server is away', async () => {
    const away = () => failure('internal', 500)
    openApp('/command-center', { 'GET usage': away, 'GET status': away })
    await waitFor(() => expect(screen.getAllByText(en.center.unknown).length).toBeGreaterThanOrEqual(3))
  })
})
