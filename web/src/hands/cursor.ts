import type { Sign } from './reader'
import type { Point } from './shape'

/** What a hand can do with a pointer. */
export interface HandPointer {
  /** `closing`: how near thumb and index finger are, from 0 to 1. */
  move: (to: Point, closing?: number) => void
  press: () => void
  release: () => void
  /** Whatever lies there goes along with the hand. */
  grab: (sign: Pick<Extract<Sign, { kind: 'grab' }>, 'phase' | 'by'>) => void
  /** The hand is gone, or does something else. What was held goes back, and nothing is clicked. */
  cancel: () => void
  /** The camera is off. */
  end: () => void
}

/**
 * Lets a hand do on the page what a mouse does, where it may not move the real one. What is under the hand gets the same
 * events that a mouse would cause. Here places are points of the window.
 */

/** Unlike any real pointer. */
export const HAND_POINTER = 7001
/** Further than this, in pixels, it is a movement and no longer a click. */
const SLACK = 14
/** So much further than the hand goes the page, because a hand gets tired. */
const PULL = 1.5
const PRESSABLE = 'a[href], button, input, select, textarea, summary, label, [role=button], [role=option], [data-grab]'

interface Press {
  target: Element
  from: Point
  last: Point
  /** What the movement does. Nothing is decided before the hand has moved far enough. */
  way: 'undecided' | 'grab' | 'slide' | 'scroll'
  scroller: Element | null
}

/** What scrolls when somebody pulls at this element. */
function scrollerOf(element: Element | null): Element | null {
  for (let one = element; one; one = one.parentElement) {
    const { overflowY, overflowX } = getComputedStyle(one)
    const roomy = /auto|scroll/
    if (roomy.test(overflowY) && one.scrollHeight > one.clientHeight + 1) return one
    if (roomy.test(overflowX) && one.scrollWidth > one.clientWidth + 1) return one
  }
  return null
}

function slide(input: HTMLInputElement, x: number) {
  const { left, width } = input.getBoundingClientRect()
  const [least, most] = [Number(input.min || 0), Number(input.max || 100)]
  const step = Number(input.step) || 1
  const wanted = least + Math.min(1, Math.max(0, (x - left) / Math.max(width, 1))) * (most - least)
  const value = String(Number((least + Math.round((wanted - least) / step) * step).toFixed(6)))
  if (value === input.value) return
  // React keeps its own setter on the element, and would not notice a change made through it.
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value)
  input.dispatchEvent(new Event('input', { bubbles: true }))
}

export function createCursor(onChoose: (select: HTMLSelectElement) => void): HandPointer {
  let at: Point = { x: 0, y: 0 }
  let aimed: Element | null = null
  let press: Press | null = null
  /** What thumb and middle finger pull at. */
  let pulled: Element | null = null

  const init = (buttons: number, detail = 0) => ({
    bubbles: true, cancelable: true, composed: true, clientX: at.x, clientY: at.y,
    screenX: at.x + window.screenX, screenY: at.y + window.screenY, button: 0, buttons, detail,
  })
  const pointer = (type: string, target: Element, buttons: number) =>
    target.dispatchEvent(new PointerEvent(type, { ...init(buttons), pointerId: HAND_POINTER, pointerType: 'mouse', isPrimary: true }))
  const mouse = (type: string, target: Element, buttons: number, detail = 1) => target.dispatchEvent(new MouseEvent(type, init(buttons, detail)))

  function aim(target: Element | null) {
    const next = target?.closest(PRESSABLE) ?? null
    if (next === aimed) return
    aimed?.removeAttribute('data-aimed')
    aimed = next
    aimed?.setAttribute('data-aimed', '')
  }

  function decide(target: Element): Press['way'] {
    if (target.closest('[data-grab]')) return 'grab'
    if (target instanceof HTMLInputElement && target.type === 'range') return 'slide'
    return 'scroll'
  }

  return {
    move(to) {
      at = to
      if (!press) {
        const target = document.elementFromPoint(at.x, at.y)
        aim(target)
        if (target) pointer('pointermove', target, 0)
        return
      }
      const { target, from, last } = press
      if (press.way === 'undecided' && Math.hypot(at.x - from.x, at.y - from.y) > SLACK) {
        press.way = decide(target)
        press.scroller = press.way === 'scroll' ? scrollerOf(target) : null
      }
      pointer('pointermove', target, 1)
      if (press.way === 'slide') slide(target as HTMLInputElement, at.x)
      // As with a finger on a screen: the page follows the hand.
      if (press.way === 'scroll') press.scroller?.scrollBy({ left: last.x - at.x, top: last.y - at.y, behavior: 'instant' })
      press.last = at
    },
    press() {
      const target = document.elementFromPoint(at.x, at.y)
      if (!target) return
      press = { target, from: at, last: at, way: 'undecided', scroller: null }
      // Only a real mouse closes a menu by pressing beside it.
      for (const menu of document.querySelectorAll<HTMLElement>('[popover="auto"], [popover=""]')) {
        const button = document.querySelector(`[popovertarget="${CSS.escape(menu.id)}"]`)
        if (menu.matches(':popover-open') && !menu.contains(target) && !button?.contains(target)) menu.hidePopover()
      }
      const free = pointer('pointerdown', target, 1)
      if (mouse('mousedown', target, 1) && free) {
        target.closest<HTMLElement>('a[href], button, input, select, textarea, summary, [tabindex]')?.focus({ preventScroll: true })
      }
    },
    release() {
      if (!press) return
      const { target, way } = press
      press = null
      pointer('pointerup', target, 0)
      mouse('mouseup', target, 0)
      if (way === 'slide') target.dispatchEvent(new Event('change', { bubbles: true }))
      if (way !== 'undecided' || !target.isConnected) return
      const select = target.closest('select')
      // The list of the browser can only be opened by a real press.
      if (select) {
        if (!select.disabled) onChoose(select)
      } else mouse('click', target, 0)
    },
    grab({ phase, by }) {
      if (phase === 'start') {
        aim(null)
        // Beside the page, for example on the navigation, it is still the page that is meant.
        pulled = scrollerOf(document.elementFromPoint(at.x, at.y)) ?? scrollerOf(document.querySelector('main'))
      } else if (phase === 'move') pulled?.scrollBy({ left: -by.x * window.innerWidth * PULL, top: -by.y * window.innerHeight * PULL, behavior: 'instant' })
      else pulled = null
    },
    cancel() {
      if (press) pointer('pointercancel', press.target, 0)
      press = null
      pulled = null
      aim(null)
    },
    end: () => undefined,
  }
}
