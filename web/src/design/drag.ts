import type { PointerEvent as Press } from 'react'

interface Way {
  /** How far it went since the last time, and where it is, in pixels of the window. */
  move: (by: { x: number; y: number }, at: { x: number; y: number }) => void
  /** `kept` is false if it was broken off, for example because the hand left the picture. */
  end?: (kept: boolean) => void
}

/** Follows a press until it ends, wherever it goes: of a mouse, a finger, a pen, or a hand in front of the camera. */
export function followPress(press: Press, { move, end }: Way): void {
  if (press.button !== 0) return
  const { pointerId } = press
  let last = { x: press.clientX, y: press.clientY }
  const over = new AbortController()
  const on = (type: string, then: (e: globalThis.PointerEvent) => void) =>
    window.addEventListener(type, (e) => (e as globalThis.PointerEvent).pointerId === pointerId && then(e as globalThis.PointerEvent), { signal: over.signal })
  const finish = (kept: boolean) => {
    over.abort()
    end?.(kept)
  }
  on('pointermove', (e) => {
    const at = { x: e.clientX, y: e.clientY }
    move({ x: at.x - last.x, y: at.y - last.y }, at)
    last = at
  })
  on('pointerup', () => finish(true))
  on('pointercancel', () => finish(false))
}
