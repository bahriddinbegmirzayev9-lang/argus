import type { HandMoves } from '../api/client'
import { failure, fakeServer, json } from '../testing/fakeServer'
import { forgetEverything } from '../testing/openApp'
import { createRealMouse, type WhyEnded } from './realMouse'

/** A server that answers when it is told to. */
function computer() {
  const heard: string[][] = []
  const waiting: ((answer: Response) => void)[] = []
  const server = fakeServer({
    'POST desktop/hand': ({ body }) => {
      const { moves } = body as HandMoves
      heard.push(moves.map(({ does, x, y }) => (does === 'aim' || does === 'press' || does === 'pull' ? `${does} ${x.toFixed(1)} ${y.toFixed(1)}` : does)))
      return new Promise((resolve) => waiting.push(resolve))
    },
    'DELETE desktop/hand': () => json(undefined, 204),
  })
  const answer = async (response = json({ on: true })) => {
    waiting.shift()!(response)
    await new Promise((resolve) => setTimeout(resolve, 0))
  }
  const ended: WhyEnded[] = []
  return { heard, answer, server, ended, mouse: createRealMouse((why) => ended.push(why)) }
}
const pull = (y: number) => ({ phase: 'move', by: { x: 0, y } }) as const

beforeEach(forgetEverything)
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('the mouse of the computer', () => {
  it('hears one message after another, with where the hand is now and all that it has pressed', async () => {
    const { heard, answer, mouse } = computer()
    mouse.move({ x: 0.1, y: 0.1 })
    mouse.move({ x: 0.2, y: 0.1 })
    mouse.move({ x: 0.3, y: 0.1 })
    mouse.press()
    mouse.move({ x: 0.4, y: 0.1 })
    mouse.move({ x: 0.5, y: 0.1 })
    mouse.release()
    expect(heard).toEqual([['aim 0.1 0.1']])
    await answer()
    expect(heard[1]).toEqual(['aim 0.3 0.1', 'press 0.3 0.1', 'aim 0.5 0.1', 'release'])
    // What was pulled adds up.
    mouse.grab({ phase: 'start', by: { x: 0, y: 0 } })
    mouse.grab(pull(0.2))
    mouse.grab(pull(0.3))
    mouse.grab({ phase: 'end', by: { x: 0, y: 0 } })
    await answer()
    expect(heard[2]).toEqual(['grab', 'pull 0.0 0.5', 'drop'])
  })

  it('is told now and then that the camera is on, but not that nothing has changed', async () => {
    const now = vi.spyOn(performance, 'now').mockReturnValue(1_000)
    const { heard, answer, mouse } = computer()
    mouse.cancel()
    await answer()
    expect(heard).toEqual([[]])
    mouse.move({ x: 0.5, y: 0.5 })
    await answer()
    for (let i = 0; i < 5; i++) mouse.move({ x: 0.5, y: 0.5 })
    expect(heard).toHaveLength(2)
    now.mockReturnValue(1_500)
    mouse.move({ x: 0.5, y: 0.5 })
    expect(heard[2]).toEqual([])
    await answer()
    mouse.cancel()
    mouse.cancel()
    expect(heard[3]).toEqual(['cancel'])
  })

  it('ends when the user clicks on the sign, or if there is nothing to move', async () => {
    const one = computer()
    one.mouse.move({ x: 0.5, y: 0.5 })
    await one.answer(json({ on: false }))
    expect(one.ended).toEqual(['sign'])
    one.mouse.press()
    expect(one.heard).toHaveLength(1)

    const other = computer()
    other.mouse.move({ x: 0.5, y: 0.5 })
    await other.answer(failure('no_desktop', 503))
    expect(other.ended).toEqual(['impossible'])
  })

  it('does nothing late: what could not be told is forgotten', async () => {
    const now = vi.spyOn(performance, 'now').mockReturnValue(1_000)
    const { heard, answer, mouse, ended } = computer()
    mouse.move({ x: 0.5, y: 0.5 })
    mouse.press()
    await answer(failure('internal', 500))
    mouse.release()
    expect(heard).toHaveLength(1)
    now.mockReturnValue(1_600)
    mouse.move({ x: 0.5, y: 0.5 })
    expect(heard[1]).toEqual(['aim 0.5 0.5'])
    expect(ended).toEqual([])
  })

  it('is let go of when the camera is turned off', () => {
    const { server, mouse, heard } = computer()
    mouse.end()
    mouse.end()
    expect(server.calls.filter(({ method }) => method === 'DELETE')).toHaveLength(1)
    mouse.move({ x: 0.5, y: 0.5 })
    expect(heard).toEqual([])
  })
})
