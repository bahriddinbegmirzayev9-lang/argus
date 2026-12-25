import type { Point, SeenHand } from '../hands/shape'

/** Shape of the picture that invented hands are seen in. */
export const ASPECT = 4 / 3

interface Drawn {
  /** Where the tip of the index finger is when it is stretched, as in a mirror, in parts of the picture. */
  at: Point
  /** From the wrist to the knuckle of the middle finger, in heights of the picture. */
  size?: number
  pose?: 'point' | 'palm' | 'fist' | 'two'
  /** How far thumb and index finger are apart. Only for a hand that points. */
  gap?: number
  /** How far thumb and middle finger are apart. Then that finger is not folded away. Only for a hand that points. */
  reach?: number
}

const KNUCKLES = [[-0.28, -0.95], [-0.05, -1], [0.17, -0.93], [0.36, -0.8]] as const
const FINGERS = { point: [1, 0, 0, 0], palm: [1, 1, 1, 1], fist: [0, 0, 0, 0], two: [1, 1, 0, 0] } as const

/** An invented hand, upright and with its back or palm to the camera, as the model would report it. */
export function handAt({ at, size = 0.3, pose = 'point', gap = 1, reach }: Drawn): SeenHand {
  const points: [number, number][] = [[0, 0], [-0.3, -0.22], [-0.52, -0.48], [-0.68, -0.72], pose === 'fist' ? [-0.1, -0.72] : [-0.86, -0.95]]
  KNUCKLES.forEach(([x, y], n) => {
    const length = [0.86, 0.95, 0.88, 0.68][n]!
    const lean = (n - 1.2) * 0.12
    if (FINGERS[pose][n]) points.push([x, y], [x + lean * 0.45, y - length * 0.48], [x + lean * 0.75, y - length * 0.77], [x + lean, y - length])
    else points.push([x, y], [x, y - 0.12], [x + 0.02, y + 0.16], [x + 0.02, y + 0.34])
  })
  if (pose === 'point') {
    // The index finger bends towards the thumb, which comes to meet it.
    const bent = Math.min(1, Math.max(0, (1 - gap) / 0.8))
    const [knuckle, open] = [points[5]!, points[8]!]
    const tip: [number, number] = [open[0] + (-0.62 - open[0]) * bent, open[1] + (-1.12 - open[1]) * bent]
    points[8] = tip
    const along = 0.77 - 0.27 * bent
    points[7] = [knuckle[0] + (tip[0] - knuckle[0]) * along - 0.1 * bent, knuckle[1] + (tip[1] - knuckle[1]) * along - 0.25 * bent]
    points[6] = [knuckle[0] - 0.02, knuckle[1] - 0.4]
    points[4] = [tip[0] - gap * 0.8, tip[1] + gap * 0.6]
  }
  if (reach !== undefined) {
    points.splice(10, 3, [-0.12, -1.38], [-0.25, -1.4], [-0.36, -1.28])
    points[4] = [-0.36 - reach * 0.8, -1.28 + reach * 0.6]
  }
  // The hand stays where it is, whatever its fingers do.
  const base = [points[5]![0] - 0.144, points[5]![1] - 0.86]
  return {
    side: 'right',
    score: 0.97,
    points: points.map(([x, y]) => ({ x: 1 - (at.x + ((x - base[0]!) * size) / ASPECT), y: at.y + (y - base[1]!) * size, z: 0 })),
    // The palm of a hand is about nine centimetres long.
    body: points.map(([x, y]) => ({ x: -x * 0.09, y: y * 0.09, z: 0 })),
  }
}
