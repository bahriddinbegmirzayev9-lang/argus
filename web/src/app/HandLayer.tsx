import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { stage } from '../core3d/stage'
import { Choice, Dialog } from '../design/controls'
import { createCursor } from '../hands/cursor'
import type { Sign } from '../hands/reader'
import { createRealMouse } from '../hands/realMouse'
import { onHands, stopHands, watchVisibility } from '../hands/tracker'
import { useT } from '../i18n'
import { useHands, useHandSettings, type HandAction } from '../state/hands'
import { toggleTalking } from '../voice/talking'
import { stopEverything } from './control'
import { destinations, pathOf, sectionOf } from './destinations'
import css from './HandLayer.module.css'
import { useUi } from './ui'

export type Grip = Extract<Sign, { kind: 'grip' }>

/** Whoever is told about two hands that hold something. The last one to ask has them. Without anybody, the core does. */
const grips: ((grip: Grip) => void)[] = []
export function onGrip(listener: (grip: Grip) => void): () => void {
  grips.push(listener)
  return () => void grips.splice(grips.indexOf(listener), 1)
}

export function turnCore({ phase, scale, turn }: Grip) {
  // Let go, it swings back to its place.
  stage.grip = phase === 'end' ? { scale: 1, turn: 0 } : { scale: Math.min(1.7, Math.max(0.55, scale)), turn: -turn }
}

/** What a sign may do while another program is in front. Anything else would change a page that nobody looks at. */
const ANYWHERE: readonly HandAction[] = ['stop', 'camera_off']

/** A list of a page can only be opened by a real press, so it is shown in Argus's own way. */
function ChooseFrom({ select, onClose }: { select: HTMLSelectElement | null; onClose: () => void }) {
  const t = useT()
  return (
    <Dialog open={select !== null} onClose={onClose} title={select?.getAttribute('aria-label') || select?.labels?.[0]?.textContent || t.hands.choose}>
      {select &&
        [...select.options].map((option) => (
          <Choice
            key={option.value}
            icon={option.selected ? 'check' : undefined}
            disabled={option.disabled}
            onClick={() => {
              select.value = option.value
              select.dispatchEvent(new Event('change', { bubbles: true }))
              onClose()
            }}
          >
            {option.label}
          </Choice>
        ))}
    </Dialog>
  )
}

/** The pointer of a hand, and what gestures do. On every page, as long as the camera is on. */
export function HandLayer() {
  const t = useT()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const on = useHands((s) => s.phase === 'on')
  const calibrating = useHands((s) => s.calibrating)
  const held = useHands((s) => s.held)
  const { mouse, everywhere, actions } = useHandSettings()
  const onlyHere = useHands((s) => s.onlyHere)
  /** The hand moves the mouse of the computer, which has a ring of its own around it. */
  const real = mouse && everywhere && !onlyHere
  const [select, setSelect] = useState<HTMLSelectElement | null>(null)
  const mark = useRef<HTMLDivElement>(null)
  const here = useRef(pathname)
  useEffect(() => void (here.current = pathname), [pathname])
  useEffect(watchVisibility, [])

  useEffect(() => {
    const element = mark.current
    if (!on || !element) return
    const cursor = real ? createRealMouse((why) => (why === 'sign' ? stopHands() : useHands.setState({ onlyHere: true }))) : createCursor(setSelect)
    const step = (by: number) => {
      const all = destinations()
      const now = all.findIndex((d) => d.id === (sectionOf(here.current) ?? 'home'))
      void navigate(all.at((now + by) % all.length)!.path)
    }
    const carryOut: Record<HandAction, () => void> = {
      none: () => undefined,
      commands: () => useUi.setState(({ overlay }) => ({ overlay: overlay === 'commands' ? null : 'commands' })),
      // The camera stays on, or the hand could not go on.
      stop: () => stopEverything({ camera: false }),
      listen: () => toggleTalking(() => void navigate('/')),
      next: () => step(1),
      previous: () => step(-1),
      back: () => void navigate(-1),
      home: () => void navigate(pathOf('home')),
      camera_off: stopHands,
    }
    // Dialogs lie above everything else in a page. What was shown last lies above them.
    const lift = () => {
      element.hidePopover()
      element.showPopover()
    }
    const watch = new MutationObserver((changes) => {
      if (changes.some(({ target }) => target instanceof HTMLDialogElement && target.open)) lift()
    })
    const toggled = (e: Event) => {
      if (e.target !== element && (e as ToggleEvent).newState === 'open') lift()
    }
    element.showPopover()
    watch.observe(document.body, { attributes: true, attributeFilter: ['open'], subtree: true })
    document.addEventListener('toggle', toggled, true)
    const quiet = calibrating
    /** Whoever was told that two hands took hold is also told that they let go. */
    let holder: ((grip: Grip) => void) | null = null
    const hold = (grip: Grip) => {
      if (grip.phase === 'start') holder = grips.at(-1) ?? turnCore
      holder?.(grip)
      if (grip.phase === 'end') holder = null
    }
    const letGo = () => {
      cursor.cancel()
      if (holder) hold({ kind: 'grip', phase: 'end', scale: 1, turn: 0, by: { x: 0, y: 0 } })
    }
    const leave = onHands((seen) => {
      const reading = seen?.reading
      if (!reading?.pointer) {
        element.dataset.state = 'away'
        letGo()
        return
      }
      const { pointer, held, gripping } = reading
      const here = { x: pointer.x * window.innerWidth, y: pointer.y * window.innerHeight }
      // Which part of a sign's time is over is shown in the middle then. The hand itself may be anywhere on the screen.
      const at = real ? { x: window.innerWidth / 2, y: window.innerHeight * 0.8 } : here
      element.style.translate = `${at.x}px ${at.y}px`
      element.style.setProperty('--closing', reading.closing.toFixed(2))
      element.style.setProperty('--part', (held?.part ?? 0).toFixed(2))
      element.dataset.state =
        quiet ? 'away' : held ? 'held' : real || !mouse || gripping ? 'away' : reading.grabbing ? 'grabbing' : reading.pressed ? 'pressed' : 'aiming'
      if (quiet) return
      if (mouse && !gripping) cursor.move(real ? pointer : here, reading.closing)
      const isInFront = !real || document.hasFocus()
      for (const sign of reading.signs) {
        if (sign.kind === 'gesture') {
          const action = useHandSettings.getState().actions[sign.gesture]
          if (isInFront || ANYWHERE.includes(action)) carryOut[action]()
        } else if (sign.kind === 'grip') {
          // What is held may be let go anywhere.
          if (isInFront || sign.phase !== 'start') hold(sign)
        } else if (!mouse) continue
        else if (sign.kind === 'grab') cursor.grab(sign)
        else cursor[sign.kind]()
      }
    })
    return () => {
      leave()
      letGo()
      cursor.end()
      watch.disconnect()
      document.removeEventListener('toggle', toggled, true)
      if (element.isConnected) element.hidePopover()
    }
  }, [on, mouse, real, calibrating, navigate])

  return (
    <>
      {on && (
        <div ref={mark} popover="manual" className={css.mark} data-state="away" aria-hidden="true">
          <i />
          {held && actions[held] !== 'none' && <small>{t.hands.actions[actions[held]]}</small>}
        </div>
      )}
      <ChooseFrom select={select} onClose={() => setSelect(null)} />
    </>
  )
}
