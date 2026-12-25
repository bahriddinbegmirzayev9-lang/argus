import { useRef, useState, type KeyboardEvent } from 'react'
import { followPress } from '../../design/drag'
import type { Point } from '../../hands/shape'
import { useT } from '../../i18n'
import css from './Gesture.module.css'

const RINGS: readonly Point[] = [{ x: 0.82, y: 0.3 }, { x: 0.2, y: 0.72 }, { x: 0.62, y: 0.78 }, { x: 0.3, y: 0.24 }, { x: 0.86, y: 0.74 }]
const START: Point = { x: 0.16, y: 0.5 }
const KEYS: Partial<Record<string, Point>> = {
  ArrowLeft: { x: -0.04, y: 0 }, ArrowRight: { x: 0.04, y: 0 }, ArrowUp: { x: 0, y: -0.08 }, ArrowDown: { x: 0, y: 0.08 },
}
const inside = ({ x, y }: Point): Point => ({ x: Math.min(0.96, Math.max(0.04, x)), y: Math.min(0.92, Math.max(0.08, y)) })

/** Something to carry from one place to another, to get used to it. It works with a mouse and with keys as well. */
export function Practice() {
  const t = useT()
  const pad = useRef<HTMLDivElement>(null)
  const [disc, setDisc] = useState(START)
  const [done, setDone] = useState(0)
  const [carried, setCarried] = useState(false)
  const ring = RINGS[done % RINGS.length]!
  const fits = Math.hypot((disc.x - ring.x) * 2, disc.y - ring.y) < 0.13

  const steer = (e: KeyboardEvent) => {
    const by = KEYS[e.key]
    if (!by) return
    e.preventDefault()
    const next = inside({ x: disc.x + by.x, y: disc.y + by.y })
    setDisc(next)
    if (Math.hypot((next.x - ring.x) * 2, next.y - ring.y) < 0.13) setDone(done + 1)
  }
  return (
    <>
      <div ref={pad} className={css.pad}>
        <i data-ring data-lit={fits || undefined} style={{ left: `${ring.x * 100}%`, top: `${ring.y * 100}%` }} />
        <button
          type="button"
          data-grab
          data-carried={carried || undefined}
          aria-label={t.hands.practiceHint}
          style={{ left: `${disc.x * 100}%`, top: `${disc.y * 100}%` }}
          onKeyDown={steer}
          onPointerDown={(e) => {
            const { width, height } = pad.current!.getBoundingClientRect()
            let at = disc
            setCarried(true)
            followPress(e, {
              move: (by) => {
                at = { x: at.x + by.x / width, y: at.y + by.y / height }
                setDisc(inside(at))
              },
              end: (kept) => {
                setCarried(false)
                const to = inside(at)
                if (kept && Math.hypot((to.x - ring.x) * 2, to.y - ring.y) < 0.13) setDone((n) => n + 1)
              },
            })
          }}
        />
      </div>
      <p role="status">{done ? t.hands.practiced(done) : t.hands.practiceHint}</p>
    </>
  )
}
