import { useEffect, useRef, useState } from 'react'
import { Button } from '../../design/controls'
import { shapeOf, type Point } from '../../hands/shape'
import { onHands } from '../../hands/tracker'
import { useT } from '../../i18n'
import { isUsable, RANGES, useHands, useHandSettings } from '../../state/hands'
import css from './Gesture.module.css'

/** Where the two dots are, in parts of the window. */
const DOTS = [{ x: 0.08, y: 0.1 }, { x: 0.92, y: 0.9 }] as const
/** The finger has to stay for this long within this part of the picture. */
const STILL_MS = 800
const STILL_FAR = 0.022
/** The second dot counts only once the hand has left the first. */
const AWAY = 0.12

const far = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y)

/** Two fingers touch if they stay nearer than this, measured by the size of the hand, and their distance hardly changes. */
const TOUCH = { index: 0.5, middle: 0.75 }
const STEADY = 0.2

/** The part of the picture that stands for the window, if the finger pointed at the two dots from there. */
export function areaFrom(first: Point, second: Point) {
  const [a, b] = DOTS
  const width = (second.x - first.x) / (b.x - a.x)
  const height = (second.y - first.y) / (b.y - a.y)
  const left = first.x - a.x * width
  const top = first.y - a.y * height
  return { left, top, right: left + width, bottom: top + height }
}

/** How near two fingers have to come from now on, if the camera sees them so far apart while they touch. */
const nearFrom = (seen: number, [least, most]: readonly [number, number]) => Math.min(most, Math.max(least, seen * 1.3 + 0.12))

const mean = (values: number[]) => values.reduce((sum, one) => sum + one, 0) / values.length

/**
 * Two dots to point at: afterwards the pointer goes where this hand can reach without effort. Then the two pinches: every
 * hand and every camera shows them a little differently.
 */
export function Calibration({ onDone }: { onDone: (worked: boolean) => void }) {
  const t = useT()
  const layer = useRef<HTMLDialogElement>(null)
  const [first, setFirst] = useState<Point | null>(null)
  const [touch, setTouch] = useState<'index' | 'middle' | null>(null)
  const [part, setPart] = useState(0)
  const [short, setShort] = useState(false)
  const dot = touch ? { x: 0.5, y: 0.2 } : DOTS[first ? 1 : 0]

  useEffect(() => {
    const element = layer.current
    element?.showModal()
    useHands.setState({ calibrating: true })
    return () => {
      useHands.setState({ calibrating: false })
      element?.close()
    }
  }, [])

  useEffect(() => {
    let kept: (Point & { at: number; apart: number })[] = []
    return onHands((seen) => {
      if (!seen) {
        onDone(false)
        return
      }
      const { reading, hands, aspect } = seen
      const shape = hands[0] && shapeOf(hands[0], aspect)
      const other = shape && (touch === 'index' ? shape.reach : shape.gap)
      const now = shape && { ...shape.tip, apart: touch === 'middle' ? shape.reach : shape.gap, at: reading.at }
      // Whoever still points may rest the thumb on the folded middle finger. That is no pinch.
      if (!now || (touch && (now.apart > TOUCH[touch] || now.apart > other! || (touch === 'middle' && shape.lifted < 1)))) {
        kept = []
        setPart(0)
        return
      }
      if (first && !touch && far(now, first) < AWAY) return
      // Everything since the finger has been where it is now, or since the fingers touch.
      const moved = kept.findLastIndex((one) => (touch ? Math.abs(one.apart - now.apart) > STEADY : far(one, now) > STILL_FAR))
      kept = [...kept.slice(moved + 1), now]
      const time = now.at - kept[0]!.at
      setPart(Math.min(1, time / STILL_MS))
      if (time < STILL_MS) return
      const place = { x: mean(kept.map((one) => one.x)), y: mean(kept.map((one) => one.y)) }
      const apart = mean(kept.map((one) => one.apart))
      const { update } = useHandSettings.getState()
      kept = []
      setPart(0)
      if (touch === 'index') {
        update({ pinch: nearFrom(apart, RANGES.pinch) })
        setTouch('middle')
      } else if (touch === 'middle') {
        update({ grab: nearFrom(apart, RANGES.grab) })
        onDone(true)
      } else if (!first) {
        setFirst(place)
        setShort(false)
      } else {
        const area = areaFrom(first, place)
        if (isUsable(area)) {
          update({ area, reach: 1 })
          setTouch('index')
        } else {
          setFirst(null)
          setShort(true)
        }
      }
    })
  }, [first, touch, onDone])

  return (
    <dialog ref={layer} className={css.calibration} aria-label={t.hands.calibrate} onCancel={() => onDone(touch !== null)}>
      <i style={{ left: `${dot.x * 100}%`, top: `${dot.y * 100}%`, '--part': part } as React.CSSProperties} data-dot />
      <div>
        {short && <p role="alert">{t.hands.calibration.short}</p>}
        <h2 role="status">{t.hands.calibration[touch ?? (first ? 'second' : 'first')]}</h2>
        <p>{touch ? t.hands.calibration.touching : t.hands.calibration.hint}</p>
        {/* What the dots have shown is kept in any case. */}
        <Button onClick={() => onDone(touch !== null)}>{touch ? t.hands.calibration.skip : t.hands.calibration.cancel}</Button>
      </div>
    </dialog>
  )
}
