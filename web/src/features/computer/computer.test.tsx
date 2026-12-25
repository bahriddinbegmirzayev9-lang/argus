import { screen, waitFor, within } from '@testing-library/react'
import type { DesktopState, PermissionOverview, Permissions } from '../../api/client'
import en from '../../i18n/en'
import { creatorState, desktopWith, failure, given, json, permissionsWith, windowOf } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

const button = (name: string | RegExp) => screen.getByRole('button', { name })
const toggle = (name: string) => screen.getByRole('switch', { name })

const EDITOR = windowOf('Mousepad', { id: 1, title: 'list.txt' })
const BROWSER = windowOf('Firefox', { id: 2, title: 'News', care: 'each', x: 900 })
const TERMINAL = windowOf('Terminal', { id: 3, title: 'zsh', care: 'look', hidden: true })
const KEYS = windowOf('KeePassXC', { id: 4, title: 'Keys', care: 'hidden' })

async function openComputer(
  state: Partial<DesktopState> = {},
  handlers: Parameters<typeof openApp>[1] = {},
  first: Partial<Permissions> = {},
) {
  let desktop = desktopWith({ windows: [EDITOR, BROWSER, TERMINAL, KEYS], ...state })
  let overview: PermissionOverview = permissionsWith({ permissions: given(first) })
  let until: number | null = null
  const app = openApp('/computer', {
    'GET desktop': () => json(desktop),
    'GET creator': () => json(creatorState({ until })),
    'POST creator/on': () => {
      until = Date.now() + 900_000
      return json({ token: 'token-1', until })
    },
    'GET permissions': () => json(overview),
    'PUT permissions': ({ body }) => {
      overview = { ...overview, permissions: body as Permissions }
      return json(overview)
    },
    ...handlers,
  })
  await screen.findByRole('heading', { level: 1, name: en.nav.computer })
  const calls = (method: string, start: string) => app.server.calls.filter((c) => c.method === method && c.path.startsWith(start))
  return { ...app, calls, change: (values: Partial<DesktopState>) => void (desktop = { ...desktop, ...values }) }
}

describe('the windows', () => {
  it('are listed with what the assistant may do in them', async () => {
    await openComputer()
    expect(await screen.findByRole('button', { name: /Mousepad\s*list\.txt/ })).toHaveTextContent(en.desktop.cares.usual)
    expect(button(/Firefox/)).toHaveTextContent(en.desktop.cares.each)
    expect(button(/Terminal/)).toHaveTextContent(en.desktop.away)
    expect(button(/KeePassXC/)).toHaveTextContent(en.desktop.cares.hidden)
  })

  it('can be used from here, one at a time', async () => {
    const { user, calls } = await openComputer({}, { 'POST desktop/windows/': () => json(undefined, 204) })
    expect(screen.queryByRole('button', { name: new RegExp(en.desktop.deeds.show) })).not.toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: /Firefox/ }))
    await user.click(button(`${en.desktop.deeds.minimize}: Firefox`))
    await waitFor(() => expect(calls('POST', 'desktop/windows/2')[0]?.body).toEqual({ do: 'minimize' }))
    // The list is read again, because the window has changed.
    await waitFor(() => expect(calls('GET', 'desktop').filter((c) => c.path === 'desktop').length).toBeGreaterThan(1))
  })

  it('say when something could not be done with them', async () => {
    const { user } = await openComputer({}, { 'POST desktop/windows/': () => failure('not_there', 409) })
    await user.click(await screen.findByRole('button', { name: /Firefox/ }))
    await user.click(button(`${en.desktop.deeds.close}: Firefox`))
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.not_there)
  })
})

describe('what would be seen', () => {
  it('is only fetched when asked for, and can be cleared', async () => {
    const { user, calls } = await openComputer({}, {
      'POST desktop/look': () => json({ text: 'button "Save"', picture: 'data:image/png;base64,AAAA' }),
    })
    await user.click(await screen.findByRole('button', { name: /Mousepad/ }))
    expect(calls('POST', 'desktop/look')).toHaveLength(0)
    await user.click(button(en.desktop.see('Mousepad')))
    expect(await screen.findByRole('img', { name: en.desktop.picture })).toHaveAttribute('src', 'data:image/png;base64,AAAA')
    expect(screen.getByLabelText(en.desktop.words)).toHaveTextContent('button "Save"')
    expect(calls('POST', 'desktop/look')[0]?.body).toEqual({ window: 1 })
    await user.click(button(en.desktop.unsee))
    expect(screen.queryByRole('img', { name: en.desktop.picture })).not.toBeInTheDocument()
    await user.click(button(en.desktop.seeAll))
    await waitFor(() => expect(calls('POST', 'desktop/look')[1]?.body).toEqual({ window: null }))
  })

  it('is not offered for windows that only the user sees', async () => {
    const { user } = await openComputer()
    await user.click(await screen.findByRole('button', { name: /KeePassXC/ }))
    expect(screen.queryByRole('button', { name: en.desktop.see('KeePassXC') })).not.toBeInTheDocument()
  })
})

describe('the switches', () => {
  it('turn seeing on together with using, and off together too', async () => {
    const { user, calls } = await openComputer()
    await screen.findByRole('switch', { name: en.desktop.control })
    await user.click(toggle(en.desktop.control))
    const dialog = await screen.findByRole('dialog', { name: en.creator.on })
    expect(calls('PUT', 'permissions')).toHaveLength(0)
    await user.click(within(dialog).getByRole('button', { name: en.creator.turnOn }))
    await waitFor(() => expect(calls('PUT', 'permissions')[0]?.body).toEqual(given({ screen: true, control: true })))
    await waitFor(() => expect(toggle(en.desktop.screen)).toHaveAttribute('aria-checked', 'true'))
    await user.click(toggle(en.desktop.screen))
    await waitFor(() => expect(calls('PUT', 'permissions')[1]?.body).toEqual(given()))
  })

  it('say what is not asked any more once full control is given', async () => {
    await openComputer({}, {}, { autonomy: 'full', screen: true, control: true })
    expect(await screen.findByText(en.desktop.fullHints.screen)).toBeInTheDocument()
    expect(screen.getByText(en.desktop.fullHints.control)).toBeInTheDocument()
    expect(screen.queryByText(en.desktop.controlHint)).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: en.security.full.title })).toBeInTheDocument()
    const [asksNow, askedBefore] = [en.desktop.limitsList(true)[2]!, en.desktop.limitsList(false)[2]!]
    expect(screen.getByText(asksNow)).toBeInTheDocument()
    expect(screen.queryByText(askedBefore)).not.toBeInTheDocument()
    expect(button(/Mousepad/)).toHaveTextContent(en.desktop.fullCares.usual)
    expect(button(/Firefox/)).toHaveTextContent(en.desktop.fullCares.each)
  })

  it('say for terminals and settings what is asked about', async () => {
    const windows = [
      windowOf('Konsole', { id: 21, care: 'commands' }),
      windowOf('Tizim sozlamalari', { id: 22, care: 'system' }),
    ]
    await openComputer({ windows }, {}, { autonomy: 'full', screen: true, control: true, commands: true })
    expect(await screen.findByText(en.desktop.fullHints.commands)).toBeInTheDocument()
    expect(button(/Konsole/)).toHaveTextContent(en.desktop.fullCares.commands)
    expect(button(/Tizim sozlamalari/)).toHaveTextContent(en.desktop.fullCares.system)
    expect(screen.getByText(en.desktop.limitsList(true)[1]!)).toBeInTheDocument()
  })

  it('say that nobody is asked where that is allowed for good', async () => {
    const windows = [
      windowOf('Konsole', { id: 21, care: 'commands' }),
      windowOf('Tizim sozlamalari', { id: 22, care: 'system' }),
      windowOf('Firefox', { id: 23, care: 'each' }),
    ]
    await openComputer({ windows }, {}, { autonomy: 'full', screen: true, control: true, commands: true, always: ['commands', 'buttons'] })
    expect(await screen.findByText(en.desktop.alwaysHints.commands)).toBeInTheDocument()
    expect(screen.getByText(en.desktop.alwaysHints.control)).toBeInTheDocument()
    expect(button(/Konsole/)).toHaveTextContent(en.desktop.fullCares.usual)
    expect(button(/Firefox/)).toHaveTextContent(en.desktop.fullCares.usual)
    expect(button(/Tizim sozlamalari/)).toHaveTextContent(en.desktop.fullCares.system)
  })

  it('let the user choose how fast the mouse moves, once it may be used', async () => {
    const { user, calls, change } = await openComputer({}, {
      'PUT desktop/pace': () => {
        change({ pace: 'slow' })
        return json(undefined, 204)
      },
    }, { screen: true, control: true })
    expect(await screen.findByRole('radio', { name: en.desktop.paces.usual })).toBeChecked()
    await user.click(screen.getByRole('radio', { name: en.desktop.paces.slow }))
    expect(calls('PUT', 'desktop/pace')[0]?.body).toEqual({ pace: 'slow' })
    await waitFor(() => expect(screen.getByRole('radio', { name: en.desktop.paces.slow })).toBeChecked())
  })

  it('do not offer that while the mouse is not used', async () => {
    await openComputer()
    await screen.findByRole('switch', { name: en.desktop.control })
    expect(screen.queryByRole('radio', { name: en.desktop.paces.slow })).not.toBeInTheDocument()
  })

  it('take commands away without Creator Mode', async () => {
    const { user, calls } = await openComputer({}, {}, { commands: true })
    await user.click(await screen.findByRole('switch', { name: en.desktop.commands }))
    await waitFor(() => expect(calls('PUT', 'permissions')[0]?.body).toEqual(given()))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('a computer that lacks something', () => {
  it('says that Wayland keeps programs apart, and offers nothing that would not work', async () => {
    await openComputer({ kind: 'wayland', windows: [], width: 0, height: 0, names: 'off' })
    expect(await screen.findByText(en.desktop.none.wayland)).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: en.desktop.programs })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: en.desktop.seeAll })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: en.desktop.namesOn })).not.toBeInTheDocument()
  })

  it('lets the user turn the names of buttons on', async () => {
    const { user, calls, change } = await openComputer({ names: 'off' }, {
      'POST desktop/names': () => {
        change({ names: 'on' })
        return json(undefined, 204)
      },
    })
    await user.click(await screen.findByRole('button', { name: en.desktop.namesOn }))
    expect(calls('POST', 'desktop/names')).toHaveLength(1)
    await waitFor(() => expect(screen.queryByRole('button', { name: en.desktop.namesOn })).not.toBeInTheDocument())
  })

  it('names what has to be installed, and never installs it itself', async () => {
    await openComputer({ missing: ['x11-apps'], names: 'missing' })
    expect(await screen.findByText(/sudo apt install x11-apps python3-gi/)).toBeInTheDocument()
  })
})

describe('programs', () => {
  const PROGRAMS = [
    { id: 'org.kde.kcalc.desktop', name: 'KCalc', about: 'Scientific calculator', care: 'usual' },
    { id: 'firefox.desktop', name: 'Firefox', about: 'Browse the web', care: 'each' },
  ]

  it('are found by what they are for, and opened', async () => {
    const { user, calls } = await openComputer({}, {
      'GET desktop/programs': () => json(PROGRAMS),
      'POST desktop/programs/': () => json(undefined, 204),
    })
    const field = await screen.findByRole('searchbox', { name: en.desktop.findProgram })
    expect(screen.queryByText('KCalc')).not.toBeInTheDocument()
    await user.type(field, 'calculator')
    await user.click(await screen.findByRole('button', { name: `${en.desktop.open}: KCalc` }))
    await waitFor(() => expect(calls('POST', 'desktop/programs/org.kde.kcalc.desktop/open')).toHaveLength(1))
    expect(await screen.findByText(en.desktop.opened('KCalc'))).toBeInTheDocument()
    await user.clear(field)
    await user.type(field, 'nothing like this')
    expect(await screen.findByText(en.desktop.noProgram)).toBeInTheDocument()
  })
})
