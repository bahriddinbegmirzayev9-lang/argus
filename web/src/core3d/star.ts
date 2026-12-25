// Kept apart from girih.ts so the interface can draw the mark without loading three.js.

/**
 * Distance from a face's middle to a star's inner corner.
 * The vertex shader repeats this formula; keep the two in step.
 */
export function starRadius(sides: number, inradius: number, contact: number): number {
  const tan = Math.tan(Math.PI / sides)
  const t = (inradius * tan) / (Math.cos(contact) + Math.sin(contact) * tan)
  return (t * Math.cos(contact)) / Math.sin(Math.PI / sides)
}

/** The same star in the plane, as an SVG path. Used for the mark and the no-WebGL view. */
export function rosettePath(sides: number, contactDegrees: number, radius: number, turn = 0): string {
  const inradius = radius
  const inner = starRadius(sides, inradius, (contactDegrees * Math.PI) / 180)
  const points: string[] = []
  for (let k = 0; k < sides; k++) {
    const mid = turn + (k * 2 * Math.PI) / sides
    const corner = mid + Math.PI / sides
    points.push(`${(Math.cos(mid) * inradius).toFixed(2)} ${(Math.sin(mid) * inradius).toFixed(2)}`)
    points.push(`${(Math.cos(corner) * inner).toFixed(2)} ${(Math.sin(corner) * inner).toFixed(2)}`)
  }
  return `M${points.join('L')}Z`
}
