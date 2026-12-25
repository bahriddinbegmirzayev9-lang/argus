/**
 * Where a face looks, from the points that the model found in it. Whose face it is, nobody finds out here: it is not
 * compared with any other, and nothing of it is kept.
 */

export interface Place {
  x: number
  y: number
}

export interface SeenFace {
  /** The middle between the eyes, as parts of the picture. */
  at: Place
  /** From one eye to the other, for a picture with a height of 1. The nearest face has the most. */
  size: number
  /** Where the head points, in degrees: to the right of the picture, and up. Into the camera is 0, 0. */
  turn: Place
  /** Where the eyes look, with the head. It is a rough guess: a few degrees more or less are normal. */
  gaze: Place
}

/** The corners of both eyes, from left to right in the picture, and the middle of the iris. */
const EYES = [
  { from: 33, to: 133, iris: 468 },
  { from: 362, to: 263, iris: 473 },
] as const

/** An eyeball has a radius of 12 mm and an eye is 30 mm wide, so the iris moves by this part of the width at most. */
const SWING = 12 / 30

const degrees = (angle: number) => (angle * 180) / Math.PI
const swung = (part: number) => degrees(Math.asin(Math.max(-1, Math.min(1, part / SWING))))
const middle = (a: Place, b: Place): Place => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 })

/** `matrix` says how the head stands before the camera: four columns of four numbers, one after the other. */
export function faceFrom(points: readonly Place[], matrix: readonly number[], aspect: number): SeenFace {
  // The third column is where the front of the head points.
  const [x, y, z] = [matrix[8]!, matrix[9]!, matrix[10]!]
  const turn = { x: degrees(Math.atan2(x, z)), y: degrees(Math.atan2(y, Math.hypot(x, z))) }
  const eyes = EYES.map(({ from, to, iris }) => {
    const [a, b, i] = [points[from]!, points[to]!, points[iris]!]
    const eye = { x: (b.x - a.x) * aspect, y: b.y - a.y }
    const seen = { x: (i.x - a.x) * aspect, y: i.y - a.y }
    const width = eye.x ** 2 + eye.y ** 2 || 1
    return {
      at: middle(a, b),
      x: swung((seen.x * eye.x + seen.y * eye.y) / width - 0.5),
      // Pictures count from the top.
      y: -swung((seen.y * eye.x - seen.x * eye.y) / width),
    }
  })
  const [one, other] = [eyes[0]!, eyes[1]!]
  const both = middle(one, other)
  return {
    at: middle(one.at, other.at),
    size: Math.hypot((other.at.x - one.at.x) * aspect, other.at.y - one.at.y),
    turn,
    gaze: { x: turn.x + both.x, y: turn.y + both.y },
  }
}

/** Cameras sit above the screen, so whoever looks at it looks a little down. */
export const looksHere = ({ gaze }: SeenFace) => Math.abs(gaze.x) < 24 && gaze.y > -38 && gaze.y < 16

/** Everybody glances aside now and then, and blinks. It has to last a moment before it counts. (ms) */
const COMES = 150
const GOES = 700

export function createAttention() {
  let since = 0
  let last = false
  let counts = false
  return (looks: boolean, at: number): boolean => {
    if (looks !== last) {
      last = looks
      since = at
    }
    if (last !== counts && at - since >= (last ? COMES : GOES)) counts = last
    return counts
  }
}
