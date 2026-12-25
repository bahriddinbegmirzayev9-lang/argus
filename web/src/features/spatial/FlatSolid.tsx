import { useMemo } from 'react'
import { Euler, Matrix4, Vector3 } from 'three'
import type { ItemOf } from '../../state/space'
import { DISTANCE, FOV, makeSolid } from './solids'

/** Half the height of what is seen where the object is. */
const HALF = DISTANCE * Math.tan((FOV * Math.PI) / 360)

/** A solid drawn with lines only, for a browser that cannot draw in three dimensions. It is calculated here instead. */
export default function FlatSolid({ item }: { item: ItemOf<'body'> }) {
  const { shape, yaw, pitch, roll, zoom } = item
  const points = useMemo(() => {
    const { faces, lines } = makeSolid(shape)
    const place = lines.getAttribute('position')
    const all = Array.from({ length: place.count }, (_, i) => new Vector3().fromBufferAttribute(place, i))
    faces.dispose()
    lines.dispose()
    return all
  }, [shape])
  const turned = new Matrix4().makeRotationFromEuler(new Euler(pitch, yaw, roll, 'ZXY')).scale(new Vector3(zoom, zoom, zoom))
  const seen = points.map((point) => {
    const { x, y, z } = point.clone().applyMatrix4(turned)
    const near = DISTANCE / Math.max(0.5, DISTANCE - z)
    return `${(x * near).toFixed(3)} ${(-y * near).toFixed(3)}`
  })
  return (
    <svg viewBox={`${-HALF} ${-HALF} ${2 * HALF} ${2 * HALF}`} aria-hidden="true">
      <path d={seen.map((at, i) => (i % 2 ? 'L' : 'M') + at).join('')} />
    </svg>
  )
}
