import { useId, useMemo, useState } from 'react'
import type { Category, Memory } from '../../api/client'
import { useT } from '../../i18n'
import css from './Sky.module.css'
import { oldestOf, place, ringsFor, SIZE, SKY } from './stars'

const INNER = 30
const OUTER = 158
const NAMES = 176
const WIDTH = 392

const point = (angle: number, radius: number) =>
  `${(Math.cos(angle) * radius).toFixed(1)} ${(Math.sin(angle) * radius).toFixed(1)}`

/** The arc that the name of one part of the sky is written on. In the lower half it runs the other way. */
function arc(i: number) {
  const size = (2 * Math.PI) / SKY.length
  const from = i * size - Math.PI / 2
  const below = Math.sin(from + size / 2) > 0.1
  const radius = below ? NAMES + 8 : NAMES
  const [start, end] = below ? [from + size, from] : [from, from + size]
  return `M${point(start, radius)}A${radius} ${radius} 0 0 ${below ? 0 : 1} ${point(end, radius)}`
}

/**
 * Every memory as a star: its part of the sky is what it is about, its distance from the centre how old it is,
 * its size when it is recalled, and hollow ones never leave this computer. The list beside it says the same in words.
 */
export function Sky({
  memories,
  now,
  lit,
  matches,
  open,
  onOpen,
  onCategory,
}: {
  memories: readonly Memory[]
  now: number
  /** The ones that come to mind for a question, or null when none is being tried. */
  lit: ReadonlySet<string> | null
  matches: (memory: Memory) => boolean
  open: string | null
  onOpen: (id: string) => void
  onCategory: (category: Category) => void
}) {
  const t = useT()
  const id = useId()
  const [pointed, setPointed] = useState<string | null>(null)
  const stars = useMemo(() => place(memories, now, INNER, OUTER), [memories, now])
  const rings = ringsFor(oldestOf(memories, now))
  const said = stars.find((star) => star.memory.id === pointed) ?? null
  return (
    <figure className={css.sky} aria-hidden="true">
      <svg viewBox={`${-WIDTH / 2} ${-WIDTH / 2} ${WIDTH} ${WIDTH}`}>
        <defs>
          {SKY.map((category, i) => (
            <path key={category} id={`${id}-${category}`} d={arc(i)} />
          ))}
        </defs>
        <g className={css.lines}>
          {SKY.map((category, i) => {
            const angle = (i * 2 * Math.PI) / SKY.length - Math.PI / 2
            return <path key={category} d={`M${point(angle, INNER)}L${point(angle, OUTER)}`} />
          })}
          {rings.map(([name], i) => (
            <circle key={name} r={INNER + ((OUTER - INNER) * (i + 1)) / rings.length} data-last={i === rings.length - 1 || undefined} />
          ))}
        </g>
        {SKY.map((category) => (
          <text
            key={category}
            className={css.name}
            data-empty={!memories.some((m) => m.category === category) || undefined}
            onClick={() => onCategory(category)}
          >
            <textPath href={`#${id}-${category}`} startOffset="50%" textAnchor="middle">
              {t.memory.categories[category]}
            </textPath>
          </text>
        ))}
        {rings.map(([name], i) => (
          <text key={name} className={css.age} y={-INNER - ((OUTER - INNER) * (i + 1)) / rings.length + 13} x="5">
            {t.memory.rings[name]}
          </text>
        ))}
        {lit &&
          stars
            .filter((star) => lit.has(star.memory.id))
            .map(({ memory, x, y }) => <path key={memory.id} className={css.ray} pathLength="1" d={`M0 0L${x.toFixed(1)} ${y.toFixed(1)}`} />)}
        <circle className={css.now} r={lit ? 4 : 2.6} data-lit={lit !== null || undefined} />
        {stars.map(({ memory, x, y, size }) => (
          <g
            key={memory.id}
            className={css.star}
            transform={`translate(${x.toFixed(1)} ${y.toFixed(1)})`}
            data-local={memory.local_only || undefined}
            data-suggested={memory.status === 'suggested' || undefined}
            data-faint={(lit ? !lit.has(memory.id) : !matches(memory)) || undefined}
            data-paused={memory.status === 'paused' || undefined}
            data-lit={lit?.has(memory.id) || undefined}
            data-open={(memory.id === open || memory.id === pointed) || undefined}
            onPointerEnter={() => setPointed(memory.id)}
            onPointerLeave={() => setPointed(null)}
            onClick={() => onOpen(memory.id)}
          >
            <circle r="9" className={css.near} />
            <circle r={size} />
          </g>
        ))}
      </svg>
      <figcaption data-said={said !== null || undefined}>{said ? said.memory.text : t.memory.chartHint}</figcaption>
    </figure>
  )
}

/** The same mark beside the memory in the list. */
export function StarMark({ memory }: { memory: Memory }) {
  return (
    <svg className={css.markIcon} width="16" height="16" viewBox="-8 -8 16 16" aria-hidden="true">
      <g
        className={css.star}
        data-local={memory.local_only || undefined}
        data-suggested={memory.status === 'suggested' || undefined}
        data-paused={memory.status === 'paused' || undefined}
      >
        <circle r={SIZE[memory.importance]} />
      </g>
    </svg>
  )
}
