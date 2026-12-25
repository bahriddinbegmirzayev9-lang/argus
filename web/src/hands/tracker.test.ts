import { useHands, useHandSettings } from '../state/hands'
import { ASPECT, handAt } from '../testing/hand'
import { inventCamera } from '../testing/handCamera'
import { fakeServer, failure } from '../testing/fakeServer'
import { forgetEverything } from '../testing/openApp'
import { cameraStream, onHands, startHands, stopHands, watchVisibility, type Seen } from './tracker'

const MODEL = { 'GET hands/model/file': () => new Response('a model') }
const phase = () => useHands.getState().phase
const failed = () => useHands.getState().failed
let camera: ReturnType<typeof inventCamera>

beforeEach(() => {
  forgetEverything()
  camera = inventCamera()
  fakeServer(MODEL)
})
afterEach(() => {
  stopHands()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('the camera', () => {
  it('is only asked for once the model is there', async () => {
    fakeServer({ 'GET hands/model/file': () => failure('not_found', 404) })
    expect(await startHands()).toBe(false)
    expect(failed()).toBe('model_missing')
    expect(camera.getUserMedia).not.toHaveBeenCalled()
  })

  it('shows hands to whoever listens, until it is turned off', async () => {
    const seen: (Seen | null)[] = []
    const leave = onHands((one) => seen.push(one))
    expect(await startHands()).toBe(true)
    expect(phase()).toBe('on')
    // Sound is never asked for.
    expect(camera.getUserMedia.mock.calls[0]![0]).toMatchObject({ audio: false })
    camera.show([handAt({ at: { x: 0.5, y: 0.4 } })], 400)
    expect(seen.at(-1)?.reading).toMatchObject({ hands: 1, aiming: true })
    expect(seen.at(-1)?.aspect).toBe(ASPECT)
    expect(useHands.getState().hands).toBe(1)

    stopHands()
    expect(camera.track.stop).toHaveBeenCalled()
    expect(camera.workers.map((one) => one.ended)).toEqual([true, true])
    expect(cameraStream()).toBeNull()
    expect(seen.at(-1)).toBeNull()
    expect(useHands.getState()).toMatchObject({ phase: 'off', hands: 0, failed: null })
    leave()
  })

  it('says why it cannot be used', async () => {
    const no = (name: string) => Promise.reject(new DOMException('no', name))
    for (const [name, code] of [['NotAllowedError', 'camera_denied'], ['NotFoundError', 'camera_missing'], ['NotReadableError', 'camera_busy']] as const) {
      camera.getUserMedia.mockImplementationOnce(() => no(name))
      expect(await startHands()).toBe(false)
      expect([failed(), phase()]).toEqual([code, 'off'])
    }
  })

  it('is let go at once if it was turned off while the browser was still asking', async () => {
    let allow: (stream: MediaStream) => void = () => undefined
    camera.getUserMedia.mockImplementationOnce(() => new Promise((resolve) => (allow = resolve)))
    const starting = startHands()
    await vi.waitFor(() => expect(camera.getUserMedia).toHaveBeenCalled())
    stopHands()
    allow(camera.stream)
    expect(await starting).toBe(false)
    expect(camera.track.stop).toHaveBeenCalled()
    expect(camera.workers).toHaveLength(0)
    expect(phase()).toBe('off')
  })

  it('turns off if it was unplugged, or if finding hands breaks', async () => {
    await startHands()
    camera.track.dispatchEvent(new Event('ended'))
    expect([failed(), phase()]).toEqual(['camera_lost', 'off'])
    await startHands()
    camera.workers.at(-1)!.say({ kind: 'failed', why: 'out of memory' })
    expect([failed(), phase()]).toEqual(['hands_failed', 'off'])
  })

  it('sends one picture at a time', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'readyState', 'get').mockReturnValue(4)
    await startHands()
    const looks = () => camera.worker('hands', 1)!.asked.filter((one) => one.kind === 'look').length
    await vi.waitFor(() => expect(looks()).toBe(1))
    await new Promise((resolve) => setTimeout(resolve, 120))
    expect(looks()).toBe(1)
    camera.show([])
    await vi.waitFor(() => expect(looks()).toBe(2))
  })

  it('shows the newest picture as soon as the last one is understood', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'readyState', 'get').mockReturnValue(4)
    await startHands()
    const looks = () => camera.worker('hands', 1)!.asked.filter((one) => one.kind === 'look').length
    await vi.waitFor(() => expect(looks()).toBe(1))
    // The camera had others meanwhile, so it does not wait for one more.
    await new Promise((resolve) => setTimeout(resolve, 80))
    camera.show([])
    await Promise.resolve()
    await Promise.resolve()
    expect(looks()).toBe(2)
  })

  it('looks for a second hand now and then, and follows both as long as they are there', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'readyState', 'get').mockReturnValue(4)
    const seen: number[] = []
    const leave = onHands((one) => one && seen.push(one.reading.hands))
    await startHands()
    const [one, two] = [camera.worker('hands', 1)!, camera.worker('hands', 2)!]
    const asked = (worker: typeof one) => worker.asked.filter(({ kind }) => kind === 'look').length
    const [left, right] = [handAt({ at: { x: 0.3, y: 0.4 } }), handAt({ at: { x: 0.7, y: 0.4 } })]
    const go = async (hands: Parameters<typeof camera.show>[0], ms: number) => {
      const before = [asked(one), asked(two)]
      for (const end = Date.now() + ms; Date.now() < end; ) {
        camera.show(hands)
        await new Promise((resolve) => setTimeout(resolve, 5))
      }
      return [asked(one) - before[0]!, asked(two) - before[1]!] as const
    }
    const [first, few] = await go([left], 450)
    expect(first).toBeGreaterThan(3 * few)
    expect(few).toBeGreaterThan(0)
    expect(new Set(seen.splice(0))).toEqual(new Set([1]))

    // The first one rests now, and every picture is read once.
    const [none, all] = await go([left, right], 300)
    expect(none).toBeLessThanOrEqual(1)
    expect(all).toBeGreaterThan(3)
    expect(seen.at(-1)).toBe(2)

    await go([left], 800)
    expect(seen.at(-1)).toBe(1)
    expect((await go([left], 200))[0]).toBeGreaterThan(3)
    leave()
  })

  it('needs fewer pictures while no hand is there', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'readyState', 'get').mockReturnValue(4)
    const looksIn = async (ms: number) => {
      const before = camera.worker('hands', 1)!.asked.length
      const end = Date.now() + ms
      while (Date.now() < end) {
        camera.show([])
        await new Promise((resolve) => setTimeout(resolve, 5))
      }
      return camera.worker('hands', 1)!.asked.length - before
    }
    await startHands()
    const busy = await looksIn(400)
    const now = performance.now.bind(performance)
    vi.spyOn(performance, 'now').mockImplementation(() => now() + 60_000)
    expect(busy).toBeGreaterThan(await looksIn(400))
  })

  it('looks on while nobody sees the page if the hand moves the mouse of the computer', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'readyState', 'get').mockReturnValue(4)
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
    const leave = watchVisibility()
    const turn = (away: boolean) => {
      hidden.mockReturnValue(away)
      document.dispatchEvent(new Event('visibilitychange'))
    }
    await startHands()
    const looks = () => camera.worker('hands', 1)!.asked.filter((one) => one.kind === 'look').length
    await vi.waitFor(() => expect(looks()).toBe(1))
    turn(true)
    expect(phase()).toBe('on')
    // Browsers show no pictures to a page that is hidden. So another worker tells it when to look.
    const clock = camera.workers.at(-1)!
    expect(clock.begin).toBeNull()
    camera.show([])
    await vi.waitFor(() => expect(looks()).toBe(2))
    camera.show([])
    clock.say(null as never)
    await vi.waitFor(() => expect(looks()).toBe(3))
    turn(false)
    expect([phase(), clock.ended]).toEqual(['on', true])
    // The camera turned off ends all of them.
    turn(true)
    stopHands()
    expect(camera.workers.every((one) => one.ended)).toBe(true)
    leave()
  })

  it('otherwise rests while nobody sees the page, and goes on afterwards', async () => {
    useHandSettings.getState().update({ everywhere: false })
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
    const leave = watchVisibility()
    const turn = (away: boolean) => {
      hidden.mockReturnValue(away)
      document.dispatchEvent(new Event('visibilitychange'))
    }
    // It was never on, so it does not turn on by itself.
    turn(true)
    turn(false)
    expect(phase()).toBe('off')
    await startHands()
    turn(true)
    expect([phase(), camera.workers[0]!.ended]).toEqual(['off', true])
    turn(false)
    await vi.waitFor(() => expect(phase()).toBe('on'))
    // The user turned it off before leaving: it stays off.
    stopHands()
    turn(true)
    turn(false)
    expect(phase()).toBe('off')
    leave()
  })
})
