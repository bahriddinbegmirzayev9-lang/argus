import type { Point } from './shape'

const alpha = (cutoff: number, seconds: number) => {
  const tau = 1 / (2 * Math.PI * cutoff)
  return 1 / (1 + tau / seconds)
}

/**
 * Takes the trembling out of a movement without making it slow: the “1 € filter” by Casiez, Roussel and Vogel (2012).
 * What hardly moves is smoothed a lot, what moves fast hardly at all.
 */
export function createFilter() {
  let last: { at: number; value: Point; speed: Point } | null = null
  return {
    /** `calm` is the lowest frequency that is let through: the smaller, the smoother. */
    next(value: Point, at: number, calm: number, eager = 5): Point {
      if (!last || at <= last.at) {
        last ??= { at, value, speed: { x: 0, y: 0 } }
        return last.value
      }
      const seconds = Math.min((at - last.at) / 1000, 0.25)
      const forSpeed = alpha(1, seconds)
      const before = last
      const axis = (name: 'x' | 'y') => {
        const raw = (value[name] - before.value[name]) / seconds
        const speed = before.speed[name] + forSpeed * (raw - before.speed[name])
        const part = alpha(calm + eager * Math.abs(speed), seconds)
        return { value: before.value[name] + part * (value[name] - before.value[name]), speed }
      }
      const [x, y] = [axis('x'), axis('y')]
      last = { at, value: { x: x.value, y: y.value }, speed: { x: x.speed, y: y.speed } }
      return last.value
    },
    reset() {
      last = null
    },
  }
}
