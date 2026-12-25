import { act, screen, waitFor, within } from '@testing-library/react'
import { stage } from '../../core3d/stage'
import en from '../../i18n/en'
import { startHands, stopHands } from '../../hands/tracker'
import { useAssistant } from '../../state/assistant'
import { useHands, useHandSettings } from '../../state/hands'
import type { HandMoves } from '../../api/client'
import { failure, json } from '../../testing/fakeServer'
import { handAt } from '../../testing/hand'
import { inventCamera } from '../../testing/handCamera'
import { forgetEverything, openApp } from '../../testing/openApp'
import { areaFrom } from './Calibration'

const FILE = { name: 'hand_landmarker.task', source: 'storage.googleapis.com', size: 7_819_105 }
const READY = { 'GET hands/model/file': () => new Response('a model'), 'GET hands/model': () => json({ ...FILE, installed: true }) }
let camera: ReturnType<typeof inventCamera>
let under: Element | null = null
const MIDDLE = { x: 0.5, y: 0.45 }

beforeEach(() => {
  forgetEverything()
  camera = inventCamera()
  under = null
  document.elementFromPoint = () => under
})
afterEach(() => {
  act(stopHands)
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const turnOn = () => act(async () => void (await startHands()))
const show = (...what: Parameters<typeof camera.show>) => act(() => camera.show(...what))
const pinch = (at = MIDDLE) => {
  show([handAt({ at })], 400)
  show([handAt({ at, gap: 0.05 })], 200)
  show([handAt({ at })], 200)
}

describe('the page for hands', () => {
  it('says how fast hands are found, and when that is too slow for signs', async () => {
    openApp('/gesture', READY)
    await turnOn()
    act(() => useHands.setState({ speed: { pictures: 30, delay: 33 } }))
    expect(await screen.findByText(en.hands.speed(30, 33))).toBeInTheDocument()
    expect(screen.queryByText(en.hands.slow)).not.toBeInTheDocument()
    act(() => useHands.setState({ speed: { pictures: 3, delay: 340 } }))
    expect(screen.getByText(en.hands.slow)).toBeInTheDocument()
  })

  it('offers the model with its name, its size and where it comes from, and fetches nothing by itself', async () => {
    let installed = false
    const { user, server } = openApp('/gesture', {
      'GET hands/model': () => json({ ...FILE, installed }),
      'POST hands/model': () => json({ ...FILE, installed: (installed = true) }),
    })
    expect(await screen.findByText('hand_landmarker.task, 7.5 MB, storage.googleapis.com')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Turn the camera on' })).toBeDisabled()
    expect(server.calls.filter((one) => one.method === 'POST')).toEqual([])
    await user.click(screen.getByRole('button', { name: 'Download the model' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Turn the camera on' })).toBeEnabled())
    expect(screen.getByRole('button', { name: 'Delete the model' })).toBeInTheDocument()
  })

  it('says on every page that the camera is on, and turns it off with one press', async () => {
    const { user, router } = openApp('/gesture', READY)
    await user.click(await screen.findByRole('button', { name: 'Turn the camera on' }))
    expect(await screen.findByText('No hand in the picture.')).toBeInTheDocument()
    show([handAt({ at: MIDDLE })], 400)
    expect(screen.getByText('One hand seen.')).toBeInTheDocument()
    await act(() => router.navigate('/memory'))
    await user.click(screen.getByRole('button', { name: 'Camera is on. Turn the camera off' }))
    expect(useHands.getState().phase).toBe('off')
    expect(camera.track.stop).toHaveBeenCalled()
    expect(screen.queryByText('Camera is on')).not.toBeInTheDocument()
  })

  it('explains what to do if the camera is refused', async () => {
    camera.getUserMedia.mockRejectedValue(new DOMException('no', 'NotAllowedError'))
    const { user } = openApp('/gesture', READY)
    await user.click(await screen.findByRole('button', { name: 'Turn the camera on' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The browser blocked the camera')
  })
})

describe('a hand that moves the mouse of the computer', () => {
  const moves = (server: ReturnType<typeof openApp>['server']) =>
    server.calls.filter(({ path }) => path === 'desktop/hand').flatMap(({ body }) => (body as HandMoves | null)?.moves.map(({ does }) => does) ?? [])
  const REAL = { ...READY, 'POST desktop/hand': () => json({ on: true }), 'DELETE desktop/hand': () => new Response(null, { status: 204 }) }
  const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 0)))

  it('clicks there, and not a second time on the page', async () => {
    const { path, server } = openApp('/', REAL)
    await turnOn()
    under = screen.getAllByRole('link', { name: /Memory/ })[0]!
    show([handAt({ at: MIDDLE })], 400)
    await settle()
    show([handAt({ at: MIDDLE, gap: 0.05 })], 200)
    await settle()
    show([handAt({ at: MIDDLE })], 200)
    await settle()
    expect(moves(server).filter((does) => does !== 'aim')).toEqual(['press', 'release'])
    expect(path()).toBe('/')
    act(stopHands)
    expect(server.calls.at(-1)).toMatchObject({ method: 'DELETE', path: 'desktop/hand' })
  })

  it('turns the camera off if the user clicks on the sign', async () => {
    openApp('/', { ...REAL, 'POST desktop/hand': () => json({ on: false }) })
    await turnOn()
    show([handAt({ at: MIDDLE })], 100)
    await waitFor(() => expect(useHands.getState().phase).toBe('off'))
  })

  it('works on the page only if the computer does not let it, and says why', async () => {
    openApp('/gesture', { ...REAL, 'POST desktop/hand': () => failure('no_desktop', 503) })
    await turnOn()
    show([handAt({ at: MIDDLE })], 100)
    expect(await screen.findByText(en.hands.onlyHere)).toBeInTheDocument()
    under = screen.getByRole('switch', { name: en.hands.everywhere })
    expect(under).toBeChecked()
    pinch()
    expect(under).not.toBeChecked()
    expect(screen.queryByText(en.hands.onlyHere)).not.toBeInTheDocument()
  })

  it('leaves the page alone while another program is in front, but can still stop the work', async () => {
    vi.spyOn(document, 'hasFocus').mockReturnValue(false)
    openApp('/', REAL)
    await turnOn()
    act(() => useAssistant.getState().setPreview('thinking'))
    show([handAt({ at: { x: 0.5, y: 0.5 }, pose: 'palm' })], 1_000)
    expect(screen.queryByRole('dialog', { name: 'Commands' })).not.toBeInTheDocument()
    show([handAt({ at: MIDDLE })], 900)
    show([handAt({ at: { x: 0.5, y: 0.5 }, pose: 'fist' })], 1_000)
    expect(useAssistant.getState().preview).toBeNull()
  })
})

describe('a hand in front of the camera', () => {
  beforeEach(() => useHandSettings.getState().update({ everywhere: false }))

  it('presses what it points at', async () => {
    const { path } = openApp('/', READY)
    await turnOn()
    under = screen.getAllByRole('link', { name: /Memory/ })[0]!
    pinch()
    await waitFor(() => expect(path()).toBe('/memory'))
  })

  it('only gives signs if the pointer is turned off', async () => {
    useHandSettings.getState().update({ mouse: false })
    const { path } = openApp('/', READY)
    await turnOn()
    under = screen.getAllByRole('link', { name: /Memory/ })[0]!
    pinch()
    expect(path()).toBe('/')
    show((part) => [handAt({ at: { x: 0.7 - 0.45 * part, y: 0.5 }, pose: 'two' })], 330)
    await waitFor(() => expect(path()).toBe('/conversations'))
  })

  it('opens the commands with a palm, and does what the user has chosen for each sign', async () => {
    const { user, path } = openApp('/gesture', READY)
    await turnOn()
    show([handAt({ at: { x: 0.5, y: 0.5 }, pose: 'palm' })], 1_000)
    expect(await screen.findByRole('dialog', { name: 'Commands' })).toBeInTheDocument()
    show([handAt({ at: MIDDLE })], 900)
    show([handAt({ at: { x: 0.5, y: 0.5 }, pose: 'palm' })], 1_000)
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Commands' })).not.toBeInTheDocument())

    await user.selectOptions(screen.getByRole('combobox', { name: 'What "Open palm" does' }), 'Go home')
    show([handAt({ at: MIDDLE })], 900)
    show([handAt({ at: { x: 0.5, y: 0.5 }, pose: 'palm' })], 1_000)
    await waitFor(() => expect(path()).toBe('/'))
  })

  it('stops the work with a fist, without losing the camera', async () => {
    openApp('/', READY)
    await turnOn()
    act(() => useAssistant.getState().setPreview('thinking'))
    show([handAt({ at: { x: 0.5, y: 0.5 }, pose: 'fist' })], 1_000)
    expect(useAssistant.getState().preview).toBeNull()
    expect(useHands.getState().phase).toBe('on')
  })

  it('turns and enlarges the core with both hands', async () => {
    openApp('/', READY)
    await turnOn()
    const both = (left: number, right: number) => [handAt({ at: { x: left, y: 0.5 }, gap: 0.05 }), handAt({ at: { x: right, y: 0.5 }, gap: 0.05 })]
    show(both(0.4, 0.6), 200)
    show((part) => both(0.4 - 0.07 * part, 0.6 + 0.07 * part), 300)
    expect(stage.grip.scale).toBeGreaterThan(1.4)
    expect(stage.grip.turn).toBeCloseTo(0)
    show([], 400)
    expect(stage.grip).toEqual({ scale: 1, turn: 0 })
  })

  it('chooses from a list', async () => {
    const { user } = openApp('/gesture', READY)
    await turnOn()
    under = screen.getByRole('combobox', { name: 'What "Fist" does' })
    pinch()
    const list = await screen.findByRole('dialog', { name: 'What "Fist" does' })
    await user.click(within(list).getByRole('button', { name: 'Go back' }))
    expect(useHandSettings.getState().actions.fist).toBe('back')
    expect(screen.queryByRole('dialog', { name: 'What "Fist" does' })).not.toBeInTheDocument()
  })

  it('is not disturbed by Escape, which stops only the work', async () => {
    const { user } = openApp('/', READY)
    await turnOn()
    await user.keyboard('{Escape}')
    expect(useHands.getState().phase).toBe('on')
  })
})

describe('adapting to the hand', () => {
  it('finds the part of the picture that stands for the window', () => {
    expect(areaFrom({ x: 0.308, y: 0.24 }, { x: 0.692, y: 0.56 })).toEqual({
      left: expect.closeTo(0.268), top: expect.closeTo(0.2), right: expect.closeTo(0.732), bottom: expect.closeTo(0.6),
    })
  })

  it('takes two dots, and says so if they were too close together', async () => {
    const { user } = openApp('/gesture', READY)
    await turnOn()
    await user.click(screen.getByRole('button', { name: 'Adapt to my hand' }))
    const at = (x: number, y: number) => show([handAt({ at: { x, y } })], 1_100)
    at(0.4, 0.3)
    expect(screen.getByText('Now at the dot in the lower right')).toBeInTheDocument()
    at(0.42, 0.45)
    expect(screen.getByRole('alert')).toHaveTextContent('too close together')
    at(0.3, 0.3)
    at(0.7, 0.62)
    const { left, top, right, bottom } = useHandSettings.getState().area
    expect([left, top, right, bottom]).toEqual([expect.closeTo(0.262, 1), expect.closeTo(0.26, 1), expect.closeTo(0.738, 1), expect.closeTo(0.66, 1)])
    // The dots are enough if somebody does not want to go on.
    await user.click(screen.getByRole('button', { name: 'Skip this' }))
    expect(screen.queryByRole('dialog', { name: 'Adapt to my hand' })).not.toBeInTheDocument()
    expect(useHands.getState().calibrating).toBe(false)
    expect(useHandSettings.getState()).toMatchObject({ pinch: 0.32, grab: 0.45 })
  })

  it('measures how this hand looks to this camera while two fingers touch', async () => {
    const { user } = openApp('/gesture', READY)
    await turnOn()
    await user.click(screen.getByRole('button', { name: 'Adapt to my hand' }))
    show([handAt({ at: { x: 0.3, y: 0.3 } })], 1_100)
    show([handAt({ at: { x: 0.7, y: 0.62 } })], 1_100)
    expect(screen.getByText('Now touch your thumb with your index finger and hold it')).toBeInTheDocument()
    // A finger that only points is not taken for two that touch, however long it does so.
    show([handAt({ at: MIDDLE })], 2_000)
    expect(screen.getByText('Now touch your thumb with your index finger and hold it')).toBeInTheDocument()
    show([handAt({ at: MIDDLE, gap: 0.2 })], 1_100)
    expect(screen.getByText('Now touch your thumb with your middle finger and hold it')).toBeInTheDocument()
    // Nor is the index finger taken for the middle one.
    show([handAt({ at: MIDDLE, gap: 0.2 })], 2_000)
    show([handAt({ at: MIDDLE, reach: 0.4 })], 1_100)
    expect(screen.queryByRole('dialog', { name: 'Adapt to my hand' })).not.toBeInTheDocument()
    const { pinch, grab } = useHandSettings.getState()
    // A bit more than what was seen, so that it also counts when the fingers only nearly touch.
    expect(pinch).toBeGreaterThan(0.25)
    expect(pinch).toBeLessThan(0.45)
    expect(grab).toBeGreaterThan(0.45)
    expect(grab).toBeLessThan(0.7)
  })
})

describe('practice', () => {
  it('works with the keyboard as well', async () => {
    const { user } = openApp('/gesture', READY)
    const disc = await screen.findByRole('button', { name: 'Carry the disc into the ring.' })
    disc.focus()
    await user.keyboard('{ArrowUp}{ArrowUp}{ArrowRight>17/}')
    expect(await screen.findByText('Done once. Here is the next ring.')).toBeInTheDocument()
  })
})
