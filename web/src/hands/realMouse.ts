import { api, ApiError, type HandMove } from '../api/client'
import { useSettings } from '../state/settings'
import type { HandPointer } from './cursor'
import type { Point } from './shape'

/** sign: the user has clicked on the sign at the edge of the screen. impossible: this computer has no mouse to be moved. */
export type WhyEnded = 'sign' | 'impossible'

/** While nothing happens, the server is told this often that the camera is still on. (ms) */
const STILL_HERE_MS = 400
/** After a message that did not arrive, the next one waits for so long. */
const LOST_MS = 500
/** Less than this is not worth telling. In parts of the way that the fingers close. */
const CLOSER = 0.08

/**
 * Lets a hand move the real mouse, so that it works in every program. No page may do that, so Argus's server does. It
 * learns where the hand points and what it presses, and nothing about the pictures. Here places are parts of the screen.
 */
export function createRealMouse(onEnd: (why: WhyEnded) => void): HandPointer {
  let waiting: HandMove[] = []
  /** One message at a time is on its way. What piles up meanwhile is put together. */
  let busy = false
  let ended = false
  let sentAt = -Infinity
  let restsUntil = -Infinity
  /** Whether the server knows of a hand. */
  let there = false
  let at: Point = { x: 0.5, y: 0.5 }
  let closing = 0

  const send = async () => {
    if (busy || ended || performance.now() < restsUntil) return
    busy = true
    sentAt = performance.now()
    const moves = waiting
    waiting = []
    let why: WhyEnded | null = null
    try {
      const { on } = await api.moveMouse(useSettings.getState().language, moves)
      if (!on) why = 'sign'
    } catch (error) {
      if (error instanceof ApiError && error.code === 'no_desktop') why = 'impossible'
      // What was held is let go by the server itself when it hears nothing. Nothing old is to happen later.
      waiting = []
      there = false
      restsUntil = performance.now() + LOST_MS
    }
    busy = false
    if (ended) return
    if (why) {
      ended = true
      onEnd(why)
    } else if (waiting.length > 0) void send()
  }

  const add = (move: HandMove) => {
    if (performance.now() < restsUntil) return
    const last = waiting.at(-1)
    // Where the hand points now counts, and not where it was. What it has pulled at counts altogether.
    if (last && last.does === move.does && (move.does === 'aim' || move.does === 'pull')) {
      waiting.pop()
      if (move.does === 'pull') move = { ...move, x: last.x + move.x, y: last.y + move.y }
    }
    waiting.push(move)
    void send()
  }
  const simply = (does: HandMove['does'], { x, y }: Point = { x: 0, y: 0 }) => add({ does, x, y, closing: 0 })
  const stillHere = () => {
    if (performance.now() - sentAt > STILL_HERE_MS) void send()
  }

  return {
    move(to, now = 0) {
      const same = there && to.x === at.x && to.y === at.y && Math.abs(now - closing) < CLOSER
      at = to
      if (same) return stillHere()
      there = true
      closing = now
      add({ does: 'aim', ...at, closing })
    },
    press: () => simply('press', at),
    release: () => simply('release'),
    grab: ({ phase, by }) => simply(phase === 'start' ? 'grab' : phase === 'move' ? 'pull' : 'drop', by),
    cancel() {
      if (there) simply('cancel')
      there = false
      stillHere()
    },
    end() {
      if (ended) return
      ended = true
      void api.letMouseGo().catch(() => undefined)
    },
  }
}
