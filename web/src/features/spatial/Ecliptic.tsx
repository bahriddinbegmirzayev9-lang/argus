import type { SpaceItem } from '../../state/space'
import { ringOf, thread, type Guides, type Rect, type Ring, type Size } from './geometry'
import css from './Spatial.module.css'

const TICKS = 120

function scaleOf({ cx, cy, rx, ry }: Ring): string {
  const at = (angle: number, out: number) => `${(cx + Math.cos(angle) * rx * out).toFixed(1)} ${(cy + Math.sin(angle) * ry * out).toFixed(1)}`
  return Array.from({ length: TICKS }, (_, i) => {
    const angle = (i / TICKS) * 2 * Math.PI
    return `M${at(angle, 1)}L${at(angle, i % 10 === 0 ? 1.045 : i % 5 === 0 ? 1.03 : 1.018)}`
  }).join('')
}

/**
 * The ring around the core, like the scale of an instrument, on which everything in the space hangs by a thread.
 * Points on it are solid for what is in use, and hollow for the rest.
 */
export function Ecliptic({ core, items, active, area, guides }: {
  /** Without it there is no ring. */
  core: Rect | null
  items: readonly SpaceItem[]
  active: string | null
  area: Size
  guides: Guides | null
}) {
  const ring = core && ringOf(core)
  return (
    <svg className={css.ecliptic} width={area.w} height={area.h} aria-hidden="true">
      {ring && (
        <>
          <ellipse cx={ring.cx} cy={ring.cy} rx={ring.rx} ry={ring.ry} />
          <path d={scaleOf(ring)} />
          {items.map((item) => {
            const tie = item.kind === 'core' ? null : thread(ring, item)
            return (
              tie && (
                <g key={item.id} data-active={item.id === active || undefined}>
                  <line x1={tie.from.x} y1={tie.from.y} x2={tie.to.x} y2={tie.to.y} />
                  <circle cx={tie.from.x} cy={tie.from.y} r="4" />
                </g>
              )
            )
          })}
        </>
      )}
      {guides?.x != null && <line className={css.guide} x1={guides.x} x2={guides.x} y1={0} y2={area.h} />}
      {guides?.y != null && <line className={css.guide} x1={0} x2={area.w} y1={guides.y} y2={guides.y} />}
    </svg>
  )
}
