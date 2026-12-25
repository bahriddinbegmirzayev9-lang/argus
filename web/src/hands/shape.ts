/** What a hand looks like, read from the 21 points that are found of it in a picture. */

export interface Point {
  x: number
  y: number
}

/** In parts of the picture, as the camera sees it. `z` is nearer to the camera the smaller it is. */
export interface Spot extends Point {
  z: number
}

export interface SeenHand {
  side: 'left' | 'right'
  score: number
  points: readonly Spot[]
  /** The same points in space, in metres, whichever way the hand is turned. Where in the picture they are is not in here. */
  body: readonly Spot[]
}

/** Numbers of the points, as MediaPipe counts them. */
export const WRIST = 0
export const THUMB = 4
export const INDEX = { knuckle: 5, joint: 6, last: 7, tip: 8 }
export const MIDDLE = { knuckle: 9, joint: 10, last: 11, tip: 12 }
export const RING = { knuckle: 13, joint: 14, tip: 16 }
export const LITTLE = { knuckle: 17, joint: 18, tip: 20 }
/** Which points are joined, to draw a hand. */
export const BONES: readonly (readonly [number, number])[] = [
  [0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [0, 17], [17, 18], [18, 19], [19, 20],
]

export type Pose = 'palm' | 'fist' | 'two' | 'other'

export interface Shape {
  /** The tip of the index finger. As in a mirror. */
  tip: Point
  /** Where the hand itself is: the five corners of its palm together. Whatever the fingers do, this hardly moves. */
  base: Point
  /** The middle of the palm. */
  center: Point
  /** Between the tips of index and middle finger. */
  tips: Point
  /** Between thumb and index finger, where something is held. */
  grasp: Point
  /** How far thumb and index finger are apart, measured by the size of the hand. */
  gap: number
  /** From 0, the index finger is stretched, to 1, it is bent as if it held something. */
  bent: number
  /** How far thumb and middle finger are apart. */
  reach: number
  /** How far up the tip of the middle finger is, from the wrist along the palm. Under 1 it is folded away. */
  lifted: number
  pose: Pose
  /** The fingers point up. */
  upright: boolean
}

const middle = (...all: Point[]): Point => ({ x: all.reduce((sum, one) => sum + one.x, 0) / all.length, y: all.reduce((sum, one) => sum + one.y, 0) / all.length })
const between = (n: number) => Math.min(1, Math.max(0, n))

const minus = (a: Spot, b: Spot): Spot => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z })
const dot = (a: Spot, b: Spot) => a.x * b.x + a.y * b.y + a.z * b.z
const far = (a: Spot, b: Spot) => Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z)

/** How far a point is from the bone between two others. */
function beside(point: Spot, from: Spot, to: Spot): number {
  const [bone, way] = [minus(to, from), minus(point, from)]
  const part = between(dot(way, bone) / Math.max(dot(bone, bone), 1e-12))
  return far(way, { x: bone.x * part, y: bone.y * part, z: bone.z * part })
}

/**
 * `aspect` is the width of the picture for a height of 1. Where something is comes from the picture. What the fingers do
 * comes from their places in space: there it does not matter from which side the camera sees them.
 */
export function shapeOf({ points, body }: SeenHand, aspect: number): Shape {
  // The user sees themselves as in a mirror.
  const at = (n: number): Point => ({ x: 1 - points[n]!.x, y: points[n]!.y })
  const [wrist, thumb, root] = [body[WRIST]!, body[THUMB]!, body[MIDDLE.knuckle]!]
  const size = Math.max(far(wrist, root), 1.25 * far(body[INDEX.knuckle]!, body[LITTLE.knuckle]!), 1e-6)
  /** More than 1 when a finger is stretched, less when it is folded into the palm. */
  const stretch = (finger: { joint: number; tip: number }) => far(body[finger.tip]!, wrist) / Math.max(far(body[finger.joint]!, wrist), 1e-6)
  const [index, long, ring, little] = [stretch(INDEX), stretch(MIDDLE), stretch(RING), stretch(LITTLE)]
  // Two fingers that hold something meet beside their tips, and one of the tips is often hidden behind the other.
  const gap = beside(thumb, body[INDEX.last]!, body[INDEX.tip]!) / size
  const reach = beside(thumb, body[MIDDLE.last]!, body[MIDDLE.tip]!) / size
  const isLong = (value: number) => value > 1.17
  const isFolded = (value: number) => value < 0.95
  const pose: Pose =
    // While something is held between two fingers, the index finger is bent, but not folded away.
    index < 0.84 && isFolded(long) && isFolded(ring) && isFolded(little)
      ? 'fist'
      : isLong(index) && isLong(long) && isLong(ring) && isLong(little) && Math.min(gap, reach) > 0.5 && far(body[INDEX.tip]!, body[LITTLE.tip]!) / size > 0.5
        ? 'palm'
        : isLong(index) && isLong(long) && isFolded(ring) && isFolded(little)
          ? 'two'
          : 'other'
  return {
    tip: at(INDEX.tip),
    base: middle(...[WRIST, INDEX.knuckle, MIDDLE.knuckle, RING.knuckle, LITTLE.knuckle].map(at)),
    center: middle(at(WRIST), at(MIDDLE.knuckle)),
    tips: middle(at(INDEX.tip), at(MIDDLE.tip)),
    grasp: middle(at(THUMB), at(INDEX.tip)),
    gap,
    bent: between((1.3 - index) / 0.15),
    reach,
    lifted: dot(minus(body[MIDDLE.tip]!, wrist), minus(root, wrist)) / Math.max(far(root, wrist), 1e-6) / size,
    pose,
    upright: points[WRIST]!.y - points[MIDDLE.knuckle]!.y > 0.6 * Math.hypot((points[WRIST]!.x - points[MIDDLE.knuckle]!.x) * aspect, points[WRIST]!.y - points[MIDDLE.knuckle]!.y),
  }
}
