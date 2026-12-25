import { act, screen, waitFor, within } from '@testing-library/react'
import en from '../i18n/en'
import ru from '../i18n/ru'
import uz from '../i18n/uz'
import { useAssistant } from '../state/assistant'
import { useSettings } from '../state/settings'
import { useTelemetry } from '../state/telemetry'
import { failure, json } from '../testing/fakeServer'
import { forgetEverything, openApp } from '../testing/openApp'
import { matchCommands, normalize, type Command } from './commands'
import { DESTINATIONS } from './destinations'

/** A microphone whose permission answer the test controls. */
function fakeMicrophone() {
  const track = { stop: vi.fn(), addEventListener: vi.fn() }
  const stream = { getTracks: () => [track], getAudioTracks: () => [track] }
  let answer!: { allow: () => void; deny: () => void }
  const getUserMedia = vi.fn(
    () =>
      new Promise((resolve, reject) => {
        answer = {
          allow: () => resolve(stream),
          deny: () => reject(new DOMException('no', 'NotAllowedError')),
        }
      }),
  )
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: {
      getUserMedia,
      enumerateDevices: () => Promise.resolve([]),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    },
  })
  const node = () => ({ connect: vi.fn((next: unknown) => next) })
  vi.stubGlobal(
    'AudioContext',
    class {
      sampleRate = 48000
      createAnalyser = () => ({
        ...node(),
        context: this,
        fftSize: 1024,
        frequencyBinCount: 512,
        getFloatTimeDomainData: vi.fn(),
        getByteFrequencyData: vi.fn(),
      })
      createMediaStreamSource = node
      createBiquadFilter = () => ({ ...node(), frequency: {}, Q: {} })
      audioWorklet = { addModule: () => Promise.resolve() }
      resume = () => Promise.resolve()
      close = () => Promise.resolve()
    },
  )
  vi.stubGlobal('AudioWorkletNode', class { port = {} })
  return { track, getUserMedia, allow: () => act(() => answer.allow()), deny: () => act(() => answer.deny()) }
}

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

const { hello } = en.home

describe('sections', () => {
  it.each(DESTINATIONS.map((d) => [d.id, d.path] as const))('opens %s', async (id, path) => {
    openApp(path)
    expect(await screen.findByRole('heading', { level: 1, name: id === 'home' ? hello : en.nav[id] })).toBeInTheDocument()
  })

  it('are all in the navigation', () => {
    openApp('/settings')
    const navigation = screen.getByRole('navigation', { name: en.shell.mainNav })
    for (const { id } of DESTINATIONS) expect(within(navigation).getByRole('link', { name: en.nav[id] })).toBeInTheDocument()
  })

  it('gives every section a different shortcut', () => {
    expect(new Set(DESTINATIONS.map((d) => d.key)).size).toBe(DESTINATIONS.length)
  })

  it('sends unknown addresses home', async () => {
    const { path } = openApp('/nowhere')
    await waitFor(() => expect(path()).toBe('/'))
  })
})

describe('languages', () => {
  const leaves = (value: unknown, path = ''): [string, unknown][] =>
    typeof value === 'object' && value !== null
      ? Object.entries(value).flatMap(([k, v]) => leaves(v, `${path}.${k}`))
      : [[path, value]]

  it.each([['uz', uz], ['ru', ru]] as const)('translates every text into %s', (_, dictionary) => {
    const source = leaves(en)
    const translated = new Map(leaves(dictionary))
    expect([...translated.keys()]).toEqual(source.map(([key]) => key))
    for (const [key, text] of source) {
      if (typeof text === 'string') expect(translated.get(key), key).not.toBe('')
    }
  })

  it('switches the whole interface at once', async () => {
    const { user } = openApp('/settings')
    await user.click(screen.getByRole('radio', { name: 'Oʻzbekcha' }))
    expect(await screen.findByRole('heading', { level: 1, name: uz.nav.settings })).toBeInTheDocument()
    expect(document.documentElement.lang).toBe('uz')
    expect(document.documentElement).toHaveAttribute('spellcheck', 'false')
    expect(localStorage.getItem('zehn.settings')).toContain('"language":"uz"')
  })
})

describe('commands', () => {
  const command = (id: string, label: string, search = label): Command => ({
    id, label, search, icon: 'home', run: () => undefined,
  })

  it('ignores accents, case and apostrophe styles', () => {
    expect(normalize('Koʻnikmalar')).toBe(normalize("KO'NIKMALAR"))
    expect(normalize('Ko‘nikmalar')).toBe('konikmalar')
  })

  it('needs every word, and ranks visible labels first', () => {
    const list = [command('a', 'High contrast'), command('b', 'Graphics', 'Graphics quality high'), command('c', 'Quality high')]
    expect(matchCommands(list, 'high quality').map((c) => c.id)).toEqual(['c', 'b'])
    expect(matchCommands(list, 'nothing')).toEqual([])
    expect(matchCommands(list, ' ')).toHaveLength(3)
  })

  it('runs a command typed in another language', async () => {
    const { user, path } = openApp()
    await user.keyboard('{Control>}k{/Control}')
    await user.keyboard('память{Enter}')
    await waitFor(() => expect(path()).toBe('/memory'))
    expect(screen.queryByRole('dialog', { name: en.commands.title })).not.toBeInTheDocument()
  })

  it('asks anything else as a question, and keeps the text if that fails', async () => {
    const { user, server } = openApp('/settings', { 'POST messages': () => failure('no_models', 503) })
    await user.keyboard('{Control>}k{/Control}')
    await user.keyboard('zzz')
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual([en.commands.ask('zzz'), en.commands.change('zzz')])
    await user.keyboard('{Enter}')
    expect(await screen.findByDisplayValue('zzz')).toBeInTheDocument()
    expect(server.calls.find((c) => c.path === 'messages')?.body).toMatchObject({ text: 'zzz', conversation_id: null })
  })
})

describe('keyboard', () => {
  it('opens commands with Ctrl+K and sections with G and a letter', async () => {
    const { user, path } = openApp()
    await user.keyboard('{Escape}gv')
    await waitFor(() => expect(path()).toBe('/voice'))
    await user.keyboard('{Control>}k{/Control}')
    expect(within(screen.getByRole('dialog', { name: en.commands.title })).getByRole('combobox')).toHaveFocus()
  })

  it('does not take letters typed into a field', async () => {
    const { user, path } = openApp()
    expect(screen.getByRole('textbox', { name: en.chat.input })).toHaveFocus()
    await user.keyboard('gv')
    expect(path()).toBe('/')
    expect(screen.getByRole('textbox', { name: en.chat.input })).toHaveValue('gv')
  })

  it('goes to the message field with a slash', async () => {
    const { user } = openApp()
    await user.keyboard('{Escape}')
    expect(document.body).toHaveFocus()
    await user.keyboard('/')
    expect(screen.getByRole('textbox', { name: en.chat.input })).toHaveFocus()
  })
})

describe('microphone', () => {
  it('waits for permission, listens, and lets go of the device on stop', async () => {
    const mic = fakeMicrophone()
    const { user } = openApp('/voice')
    await user.click(screen.getByRole('button', { name: en.voice.try }))
    expect(useAssistant.getState().state).toBe('awaiting_permission')
    mic.allow()
    await waitFor(() => expect(useAssistant.getState().state).toBe('listening'))
    await user.click(screen.getByRole('button', { name: `${en.voice.sign}. ${en.voice.off}` }))
    expect(useAssistant.getState().state).toBe('idle')
    expect(mic.track.stop).toHaveBeenCalled()
  })

  it('explains a refusal', async () => {
    const mic = fakeMicrophone()
    const { user } = openApp('/voice')
    await user.click(screen.getByRole('button', { name: en.voice.try }))
    mic.deny()
    expect(await screen.findByText(en.details.mic_denied)).toBeInTheDocument()
  })

  it('never turns on if permission arrives after Stop', async () => {
    const mic = fakeMicrophone()
    const { user } = openApp('/voice')
    await user.click(screen.getByRole('button', { name: en.voice.try }))
    await user.keyboard('{Escape}')
    expect(useAssistant.getState().state).toBe('idle')
    mic.allow()
    await waitFor(() => expect(mic.track.stop).toHaveBeenCalled())
    expect(useAssistant.getState().state).toBe('idle')
  })
})

describe('honest display', () => {
  it('marks a preview as a preview and keeps it out of the history', async () => {
    const { user } = openApp('/settings')
    await user.click(await screen.findByRole('button', { name: en.states.executing }))
    expect(await screen.findByRole('heading', { name: en.home.preview(en.states.executing) })).toBeInTheDocument()
    expect(useAssistant.getState()).toMatchObject({ state: 'idle', log: [] })
    await user.click(screen.getByRole('button', { name: en.home.endPreview }))
    expect(await screen.findByRole('heading', { name: hello })).toBeInTheDocument()
  })

  it('draws the core flat where WebGL is missing, in the place that is kept free for it', async () => {
    const { router } = openApp('/')
    const core = await screen.findByRole('img', { name: en.home.coreLabel(en.states.idle) })
    expect(core.querySelector('svg')).toBeInTheDocument()
    expect(document.querySelectorAll('[data-view] svg')).toHaveLength(0)
    // Elsewhere nothing is kept free. There it rests in the corner.
    await act(() => router.navigate('/settings'))
    expect(document.querySelectorAll('[data-view="away"] svg')).toHaveLength(1)
    // With WebGL there is nothing flat, and the core can be turned.
    act(() => useTelemetry.getState().report({ webglFailed: false }))
    expect(document.querySelectorAll('[data-view] svg')).toHaveLength(0)
  })

  it('shows "not measured" instead of inventing numbers', async () => {
    openApp('/command-center', { 'GET usage': () => failure('internal', 500), 'GET status': () => failure('internal', 500) })
    const main = await screen.findByRole('main')
    // This test environment has no WebGL, and the page must say so.
    expect(within(main).getByText(en.center.noWebgl)).toBeInTheDocument()
    act(() => useTelemetry.getState().report({ webglFailed: false }))
    expect(within(main).getAllByText(en.center.unknown).length).toBeGreaterThan(0)
  })

  it('spares the processor the 3D core, unless the user wants it', async () => {
    openApp('/command-center')
    const main = await screen.findByRole('main')
    act(() => useTelemetry.getState().report({ webglFailed: false, gpu: 'ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device))' }))
    expect(within(main).getByText(en.center.noCard)).toBeInTheDocument()
    act(() => useSettings.setState({ quality: 'low' }))
    // The stage tells anew that this environment has no WebGL.
    act(() => useTelemetry.getState().report({ webglFailed: false, gpu: 'Google SwiftShader' }))
    expect(within(main).queryByText(en.center.noCard)).not.toBeInTheDocument()
    expect(within(main).getByText(en.center.gpu)).toBeInTheDocument()
  })

  it('says how to start the server while it is not running, and goes on once it is', async () => {
    const { server } = openApp('/', { 'GET models': () => new Response('', { status: 500 }) })
    expect(await screen.findByText('uv run --project server argus')).toBeInTheDocument()
    server.on('GET models', () => json({ usual: null, providers: [] }))
    expect(await screen.findByText(new RegExp(en.errors.no_models), undefined, { timeout: 4000 })).toBeInTheDocument()
  })
})
