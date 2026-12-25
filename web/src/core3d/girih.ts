import { Vector3 } from 'three'

/**
 * Girih geometry: the star-and-polygon patterns of Islamic architecture, built
 * with Hankin's "polygons in contact" method. From the midpoint of every polygon
 * edge two strands leave at a fixed contact angle, and strands from neighbouring
 * edges meet to form a star. Changing that one angle reshapes the whole pattern,
 * which is how the core opens and closes.
 *
 * The polygons are the faces of a truncated icosidodecahedron, so the sphere
 * carries ten-, six- and four-pointed stars that meet without gaps.
 */
const PHI = (1 + Math.sqrt(5)) / 2

export interface Face {
  sides: 4 | 6 | 10
  /** Unit vector through the middle of the face. */
  axis: Vector3
  /** Corner positions on the unit sphere, in order around the axis. */
  corners: Vector3[]
}

const signs = [1, -1] as const

/** Removes duplicates that differ only by rounding. */
function unique(points: Vector3[]): Vector3[] {
  const seen = new Map<string, Vector3>()
  for (const p of points) {
    const key = p.toArray().map((n) => (Math.round(n * 1e4) || 0).toString()).join()
    if (!seen.has(key)) seen.set(key, p)
  }
  return [...seen.values()]
}

/** Every even permutation and sign change of one coordinate triple. */
function orbit(x: number, y: number, z: number): Vector3[] {
  const out: Vector3[] = []
  for (const [a, b, c] of [
    [x, y, z],
    [y, z, x],
    [z, x, y],
  ] as const)
    for (const i of signs)
      for (const j of signs) for (const k of signs) out.push(new Vector3(a * i, b * j, c * k))
  return out
}

function corners(): Vector3[] {
  const inv = 1 / PHI
  return unique([
    ...orbit(inv, inv, 3 + PHI),
    ...orbit(2 * inv, PHI, 1 + 2 * PHI),
    ...orbit(inv, PHI * PHI, -1 + 3 * PHI),
    ...orbit(2 * PHI - 1, 2, 2 + PHI),
    ...orbit(PHI, 3, 2 * PHI),
  ]).map((v) => v.normalize())
}

const axes = {
  10: () => unique(orbit(0, PHI, 1)),
  6: () => unique([...orbit(1, 1, 1), ...orbit(0, 1 / PHI, PHI)]),
  4: () => unique([...orbit(0, 0, 1), ...orbit(0.5, PHI / 2, (PHI * PHI) / 2)]),
}

export function buildFaces(): Face[] {
  const all = corners()
  const faces: Face[] = []
  for (const sides of [10, 6, 4] as const) {
    for (const raw of axes[sides]()) {
      const axis = raw.normalize()
      const nearest = [...all].sort((a, b) => b.dot(axis) - a.dot(axis)).slice(0, sides)
      const u = nearest[0]!.clone().projectOnPlane(axis).normalize()
      const v = new Vector3().crossVectors(axis, u)
      const angle = (p: Vector3) => Math.atan2(p.dot(v), p.dot(u))
      faces.push({ sides, axis, corners: nearest.sort((a, b) => angle(a) - angle(b)) })
    }
  }
  return faces
}

export interface Strands {
  count: number
  center: Float32Array
  /** Unit direction from the face's middle to an edge midpoint. */
  toMid: Float32Array
  /** Unit direction from the face's middle to a corner. */
  toCorner: Float32Array
  /** tan(pi/n), sin(pi/n), inradius, search order (0 to 1). */
  info: Float32Array
  seed: Float32Array
}

/** One entry per strand: from an edge midpoint to a star's inner corner. */
export function buildStrands(faces: Face[] = buildFaces()): Strands {
  const count = faces.reduce((n, f) => n + f.sides * 2, 0)
  const s: Strands = {
    count,
    center: new Float32Array(count * 3),
    toMid: new Float32Array(count * 3),
    toCorner: new Float32Array(count * 3),
    info: new Float32Array(count * 4),
    seed: new Float32Array(count),
  }
  // Distance from one starting face, so a highlight can spread like a search.
  const origin = faces[0]!.axis
  let i = 0
  for (const face of faces) {
    const center = face.corners
      .reduce((sum, c) => sum.add(c), new Vector3())
      .divideScalar(face.sides)
    for (let k = 0; k < face.sides; k++) {
      const a = face.corners[k]!
      const b = face.corners[(k + 1) % face.sides]!
      const mid = a.clone().add(b).multiplyScalar(0.5).sub(center)
      const inradius = mid.length()
      mid.normalize()
      for (const corner of [a, b]) {
        const toCorner = corner.clone().sub(center).normalize()
        center.toArray(s.center, i * 3)
        mid.toArray(s.toMid, i * 3)
        toCorner.toArray(s.toCorner, i * 3)
        const onSphere = center.clone().addScaledVector(mid, inradius).normalize()
        s.info.set(
          [
            Math.tan(Math.PI / face.sides),
            Math.sin(Math.PI / face.sides),
            inradius,
            onSphere.angleTo(origin) / Math.PI,
          ],
          i * 4,
        )
        s.seed[i] = Math.abs((Math.sin(i * 127.1 + 311.7) * 43758.5453) % 1)
        i++
      }
    }
  }
  return s
}
