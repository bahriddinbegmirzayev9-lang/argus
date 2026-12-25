import {
  BufferGeometry, ConeGeometry, CylinderGeometry, DodecahedronGeometry, EdgesGeometry, EllipseCurve, BoxGeometry, Float32BufferAttribute,
  SphereGeometry, TorusGeometry,
} from 'three'
import type { Shape } from './shapes'

/** From where objects are seen, and how wide the view is, in degrees. */
export const DISTANCE = 6.6
export const FOV = 30

/** three.js makes these like round things with few sides, and lights them like round ones. */
function flat(round: BufferGeometry): BufferGeometry {
  const faces = round.toNonIndexed()
  round.dispose()
  faces.computeVertexNormals()
  return faces
}

const FACES: Record<Shape, () => BufferGeometry> = {
  cube: () => new BoxGeometry(1.55, 1.55, 1.55),
  prism: () => flat(new CylinderGeometry(1.15, 1.15, 1.8, 3)),
  pyramid: () => flat(new ConeGeometry(1.35, 1.8, 4).rotateY(Math.PI / 4)),
  cylinder: () => new CylinderGeometry(0.95, 0.95, 1.85, 96),
  cone: () => new ConeGeometry(1.1, 1.95, 96),
  sphere: () => new SphereGeometry(1.2, 72, 48),
  torus: () => new TorusGeometry(0.95, 0.38, 40, 120).rotateX(Math.PI / 2),
  dodecahedron: () => new DodecahedronGeometry(1.3),
}

/** Circles in the planes that a drawing on paper would show. */
function circles(all: readonly { r: number; y?: number; upright?: number; aside?: number }[]): BufferGeometry {
  const points: number[] = []
  for (const { r, y = 0, upright, aside = 0 } of all) {
    const round = new EllipseCurve(0, 0, r, r).getPoints(120)
    round.slice(1).forEach((to, i) => {
      for (const { x, y: z } of [round[i]!, to]) {
        if (upright === undefined) points.push(x, y, z)
        else points.push((x + aside) * Math.cos(upright), z, (x + aside) * Math.sin(upright))
      }
    })
  }
  return new BufferGeometry().setAttribute('position', new Float32BufferAttribute(points, 3))
}

const LINES: Partial<Record<Shape, () => BufferGeometry>> = {
  sphere: () => circles([{ r: 1.2 }, { r: 1.2, upright: 0 }, { r: 1.2, upright: Math.PI / 2 }]),
  torus: () =>
    circles([{ r: 1.33 }, { r: 0.57 }, ...Array.from({ length: 8 }, (_, i) => ({ r: 0.38, aside: 0.95, upright: (i * Math.PI) / 4 }))]),
}

export function makeSolid(shape: Shape): { faces: BufferGeometry; lines: BufferGeometry } {
  const faces = FACES[shape]()
  return { faces, lines: LINES[shape]?.() ?? new EdgesGeometry(faces, 25) }
}
