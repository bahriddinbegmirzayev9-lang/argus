import type { ItemOf } from '../../state/space'

export type Shape = ItemOf<'body'>['shape']
export const SHAPES = ['cube', 'prism', 'pyramid', 'cylinder', 'cone', 'sphere', 'torus', 'dodecahedron'] as const satisfies readonly Shape[]

/** What school books say about them: volume, and the area of the surface. */
export const FORMULAS: Record<Shape, readonly [string, string]> = {
  cube: ['V = a³', 'S = 6a²'],
  prism: ['V = S₀h', 'S = 2S₀ + Ph'],
  pyramid: ['V = ⅓S₀h', 'S = S₀ + ½Pl'],
  cylinder: ['V = πr²h', 'S = 2πr(r + h)'],
  cone: ['V = ⅓πr²h', 'S = πr(r + l)'],
  sphere: ['V = 4⁄3 πr³', 'S = 4πr²'],
  torus: ['V = 2π²Rr²', 'S = 4π²Rr'],
  dodecahedron: ['V = ¼(15 + 7√5)a³', 'S = 3√(25 + 10√5) a²'],
}
