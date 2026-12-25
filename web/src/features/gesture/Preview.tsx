import { useEffect, useRef } from 'react'
import { BONES, INDEX, THUMB, type SeenHand } from '../../hands/shape'
import { cameraStream, onHands, type Seen } from '../../hands/tracker'
import { useT } from '../../i18n'
import { useHands, useHandSettings } from '../../state/hands'
import css from './Gesture.module.css'

function drawHand(pen: CanvasRenderingContext2D, hand: SeenHand, width: number, height: number, closing: number) {
  const at = (n: number): [number, number] => [(1 - hand.points[n]!.x) * width, hand.points[n]!.y * height]
  pen.lineWidth = 1.5
  pen.globalAlpha = 0.75
  pen.beginPath()
  for (const [from, to] of BONES) {
    pen.moveTo(...at(from))
    pen.lineTo(...at(to))
  }
  pen.stroke()
  pen.globalAlpha = 1
  for (let n = 0; n < hand.points.length; n++) {
    pen.beginPath()
    pen.arc(...at(n), n === INDEX.tip || n === THUMB ? 4.5 : 2.2, 0, 7)
    pen.fill()
  }
  // The thread between thumb and index finger is what a pinch pulls together.
  pen.lineWidth = 1 + 3 * closing
  pen.setLineDash(closing === 1 ? [] : [3, 5])
  pen.beginPath()
  pen.moveTo(...at(THUMB))
  pen.lineTo(...at(INDEX.tip))
  pen.stroke()
  pen.setLineDash([])
}

function draw(canvas: HTMLCanvasElement, seen: Seen | null) {
  const pen = canvas.getContext('2d')
  if (!pen) return
  const { clientWidth: width, clientHeight: height } = canvas
  const fine = window.devicePixelRatio
  if (canvas.width !== Math.round(width * fine) || canvas.height !== Math.round(height * fine)) {
    canvas.width = Math.round(width * fine)
    canvas.height = Math.round(height * fine)
  }
  pen.setTransform(fine, 0, 0, fine, 0, 0)
  pen.clearRect(0, 0, width, height)
  if (!seen) return
  pen.strokeStyle = pen.fillStyle = getComputedStyle(canvas).color
  const { area } = useHandSettings.getState()
  pen.globalAlpha = 0.4
  pen.lineWidth = 1
  pen.setLineDash([2, 6])
  pen.strokeRect(area.left * width, area.top * height, (area.right - area.left) * width, (area.bottom - area.top) * height)
  pen.setLineDash([])
  seen.hands.forEach((hand, i) => drawHand(pen, hand, width, height, i === 0 ? seen.reading.closing : 0))
}

/** What the camera sees, and what is understood of it. It is drawn here and nowhere else. */
export function Preview() {
  const t = useT()
  const on = useHands((s) => s.phase === 'on')
  const video = useRef<HTMLVideoElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const element = video.current
    if (!on || !element) return
    element.srcObject = cameraStream()
    void element.play().catch(() => undefined)
    return () => void (element.srcObject = null)
  }, [on])
  useEffect(() => onHands((seen) => canvas.current && draw(canvas.current, seen)), [])
  return (
    <div className={css.picture} data-on={on} role="img" aria-label={t.hands.picture}>
      <video ref={video} muted playsInline />
      <canvas ref={canvas} />
      {!on && <p>{t.hands.isOff}</p>}
    </div>
  )
}
