import { buildFaces, buildStrands } from './girih'
import { rosettePath, starRadius } from './star'

const faces = buildFaces()

describe('girih geometry', () => {
  it('builds a truncated icosidodecahedron', () => {
    expect(faces.filter((f) => f.sides === 10)).toHaveLength(12)
    expect(faces.filter((f) => f.sides === 6)).toHaveLength(20)
    expect(faces.filter((f) => f.sides === 4)).toHaveLength(30)
  })

  it('makes every face regular', () => {
    for (const face of faces) {
      const edges = face.corners.map((c, i) => c.distanceTo(face.corners[(i + 1) % face.sides]!))
      for (const e of edges) expect(e).toBeCloseTo(edges[0]!, 5)
      for (const c of face.corners) expect(c.dot(face.axis)).toBeCloseTo(face.corners[0]!.dot(face.axis), 5)
    }
  })

  it('shares every edge between exactly two faces, so stars meet without gaps', () => {
    const uses = new Map<string, number>()
    for (const f of faces)
      f.corners.forEach((c, i) => {
        const mid = c.clone().add(f.corners[(i + 1) % f.sides]!)
        const key = mid.toArray().map((n) => (Math.round(n * 1000) || 0).toString()).join()
        uses.set(key, (uses.get(key) ?? 0) + 1)
      })
    expect(uses.size).toBe(180)
    expect([...uses.values()].every((n) => n === 2)).toBe(true)
  })

  it('makes 720 strands with finite values', () => {
    const s = buildStrands(faces)
    expect(s.count).toBe(720)
    for (const list of [s.center, s.toMid, s.toCorner, s.info, s.seed])
      expect(list.every(Number.isFinite)).toBe(true)
  })

  it('opens to the polygon itself and shuts at the middle', () => {
    const inradius = 0.5
    expect(starRadius(10, inradius, 0)).toBeCloseTo(inradius / Math.cos(Math.PI / 10), 6)
    expect(starRadius(10, inradius, Math.PI / 2)).toBeCloseTo(0, 6)
  })

  it('draws a closed star with two points per side', () => {
    const path = rosettePath(10, 72, 10)
    expect(path.startsWith('M')).toBe(true)
    expect(path.endsWith('Z')).toBe(true)
    expect(path.split('L')).toHaveLength(20)
  })
})
