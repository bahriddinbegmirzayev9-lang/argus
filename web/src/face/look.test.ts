import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { stage } from '../core3d/stage'
import { startHands, stopHands } from '../hands/tracker'
import { saidElsewhere, useFace } from '../state/face'
import { useHands, useHandSettings } from '../state/hands'
import { fakeServer } from '../testing/fakeServer'
import { inventCamera } from '../testing/handCamera'
import { forgetEverything } from '../testing/openApp'
import { createAttention, faceFrom, looksHere, type Place, type SeenFace } from './look'

const turned = (yaw: number, pitch: number) => {
  const [a, b] = [(yaw * Math.PI) / 180, (pitch * Math.PI) / 180]
  const matrix = Array.from({ length: 16 }, (_, i): number => (i % 5 === 0 ? 1 : 0))
  matrix.splice(8, 3, Math.sin(a) * Math.cos(b), Math.sin(b), Math.cos(a) * Math.cos(b))
  return matrix
}

/** A face whose eyes are 0.06 wide, with the irises moved by parts of that. */
function face({ yaw = 0, pitch = 0, eyes = { x: 0, y: 0 }, at = { x: 0.5, y: 0.4 } } = {}): SeenFace {
  const points: Place[] = Array.from({ length: 478 }, () => at)
  const eye = (from: number, to: number, iris: number, x: number) => {
    points[from] = { x: x - 0.03, y: at.y }
    points[to] = { x: x + 0.03, y: at.y }
    points[iris] = { x: x + eyes.x * 0.06, y: at.y + eyes.y * 0.06 }
  }
  eye(33, 133, 468, at.x - 0.08)
  eye(362, 263, 473, at.x + 0.08)
  return faceFrom(points, turned(yaw, pitch), 1)
}

describe('where a face looks', () => {
  it('is where the head points, if the eyes look straight ahead', () => {
    const { turn, gaze, at, size } = face({ yaw: 30, pitch: -10 })
    expect([turn.x, turn.y, gaze.x, gaze.y].map(Math.round)).toEqual([30, -10, 30, -10])
    expect([at.x, at.y, size].map((n) => Number(n.toFixed(3)))).toEqual([0.5, 0.4, 0.16])
  })

  it('takes in how the eyes are turned', () => {
    // Half of the most that an iris can move is 30 degrees, and pictures count from the top.
    const { gaze } = face({ eyes: { x: 0.2, y: 0.2 } })
    expect([gaze.x, gaze.y].map(Math.round)).toEqual([30, -30])
    // The head points aside, and the eyes look back.
    expect(looksHere(face({ yaw: 30, eyes: { x: -0.2, y: 0 } }))).toBe(true)
    expect(looksHere(face({ yaw: 30 }))).toBe(false)
  })

  it('counts looking down at the screen, but not at the desk or the ceiling', () => {
    expect([10, -20, -50, 30].map((pitch) => looksHere(face({ pitch })))).toEqual([true, true, false, false])
  })

  it('needs a moment, so a glance aside changes nothing', () => {
    const attention = createAttention()
    const seen = (looks: boolean, from: number, to: number) => {
      let last = false
      for (let at = from; at <= to; at += 50) last = attention(looks, at)
      return last
    }
    expect(seen(true, 0, 100)).toBe(false)
    expect(seen(true, 150, 300)).toBe(true)
    expect(seen(false, 350, 900)).toBe(true)
    expect(seen(true, 950, 1000)).toBe(true)
    expect(seen(false, 1050, 1800)).toBe(false)
  })
})

describe('following a face', () => {
  let camera: ReturnType<typeof inventCamera>
  const files = { 'GET hands/model/file': () => new Response('hands'), 'GET faces/model/file': () => new Response('faces') }
  beforeEach(() => {
    forgetEverything()
    camera = inventCamera()
  })
  afterEach(() => {
    stopHands()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('happens only when the user wants it', async () => {
    const server = fakeServer(files)
    await startHands()
    expect(camera.worker('face', 2)).toBeUndefined()
    expect(server.calls.some(({ path }) => path.startsWith('faces'))).toBe(false)
  })

  it('goes on with hands alone if its file is missing', async () => {
    fakeServer({ 'GET hands/model/file': files['GET hands/model/file'] })
    useHandSettings.setState({ face: true })
    expect(await startHands()).toBe(true)
    expect(camera.worker('face', 2)).toBeUndefined()
  })

  it('goes on with hands alone if faces cannot be found, and says so', async () => {
    fakeServer(files)
    useHandSettings.setState({ face: true })
    camera.broken.push('face')
    expect(await startHands()).toBe(true)
    expect([useHands.getState().phase, useFace.getState().broken]).toEqual(['on', true])
    stopHands()

    camera.broken.length = 0
    await startHands()
    expect(useFace.getState().broken).toBe(false)
    camera.worker('face', 2)!.say({ kind: 'failed', why: 'out of memory' })
    expect([useHands.getState().phase, useFace.getState().broken, camera.worker('face', 2)!.ended]).toEqual(['on', true, true])
    camera.show([], 100)
    expect(useHands.getState().phase).toBe('on')
  })

  it('turns the core with the head, and knows whether somebody looks at the screen', async () => {
    fakeServer(files)
    useHandSettings.setState({ face: true, onlyLooking: true })
    await startHands()
    const far = { ...face({ yaw: 60, at: { x: 0.8, y: 0.5 } }), size: 0.05 }
    camera.show([], 500, [far, face({ at: { x: 0.25, y: 0.4 } })])
    // The nearest one counts, and left in the picture is right for the user.
    expect(stage.head).toEqual({ x: 0.5, y: expect.closeTo(0.2) as number })
    expect(useFace.getState()).toMatchObject({ faces: 2, looking: true })
    expect(saidElsewhere(Date.now())).toBe(false)

    camera.show([], 1200, [face({ yaw: 50 })])
    expect(useFace.getState()).toMatchObject({ faces: 1, looking: false })
    expect(saidElsewhere(Date.now() + 5000)).toBe(true)
    useHandSettings.setState({ onlyLooking: false })
    expect(saidElsewhere(Date.now() + 5000)).toBe(false)

    useHandSettings.setState({ onlyLooking: true })
    stopHands()
    expect([stage.head, useFace.getState().faces]).toEqual([null, 0])
    // Without the camera nobody can know where the user looks.
    expect(saidElsewhere(Date.now() + 5000)).toBe(false)
  })
})
