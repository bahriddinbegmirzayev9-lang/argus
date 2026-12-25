import { createFilter } from './filter'
import { shapeOf, type Point, type SeenHand, type Shape } from './shape'

/**
 * Turns the hands in one picture after another into what the user means by them: where they point, what they press
 * and hold, and gestures. It knows nothing about a camera or a page, so all of it can be tested with invented hands.
 */

export const STILL = ['palm', 'fist', 'raise'] as const
export const SWIPES = ['swipe_left', 'swipe_right'] as const
export type StillGesture = (typeof STILL)[number]
export type Gesture = StillGesture | (typeof SWIPES)[number]

/** The part of the picture in which the hand moves comfortably. It stands for the whole window. As in a mirror. */
export interface Area {
  left: number
  top: number
  right: number
  bottom: number
}

export interface ReaderOptions {
  area: Area
  /** How far the pointer goes for the same movement. 1 is as calibrated. */
  reach: number
  /** 0 follows every trembling, 1 is very calm and a little slow. */
  calm: number
  /** Movements smaller than this part of the window are ignored. */
  still: number
  /** How near thumb and index finger have to come, measured by the size of the hand. */
  pinch: number
  /** The same for thumb and middle finger, whose tip is seen less well. */
  grab: number
  /** How long a gesture has to be held, in milliseconds. */
  dwell: number
  /** How far two fingers have to move to the side, in parts of the picture. */
  swipe: number
}

export type Sign =
  | { kind: 'press' }
  | { kind: 'release' }
  /** What was held is let go without anything happening. */
  | { kind: 'cancel' }
  | { kind: 'gesture'; gesture: Gesture }
  /** Thumb and middle finger hold what lies there and pull it along. `by` counts from the last time, in parts of the window. */
  | { kind: 'grab'; phase: 'start' | 'move' | 'end'; by: Point }
  /** Both hands hold something. `scale` and `turn` count from where they took it. */
  | { kind: 'grip'; phase: 'start' | 'move' | 'end'; scale: number; turn: number; by: Point }

export interface Reading {
  at: number
  /** How many hands are seen. */
  hands: number
  /** Where the hand points, in parts of the window. Null without a hand. */
  pointer: Point | null
  /** Whether the pointer follows the hand now. A fist or two fingers mean something else. */
  aiming: boolean
  /** From 0, open, to 1, thumb and index finger are together. */
  closing: number
  pressed: boolean
  /** Thumb and middle finger are together. The pointer stays where it is meanwhile. */
  grabbing: boolean
  gripping: boolean
  /** A gesture that is being held, and which part of the time is over. */
  held: { gesture: StillGesture; part: number } | null
  signs: Sign[]
}

/** For how long a hand may be missing, for example while it moves fast. */
const LOST_MS = 260
/** A finger has to stay for this long before it counts, so that a single bad picture does nothing. */
const SURE_MS = 30
/**
 * A thumb that has rested on the middle finger all the time takes hold later than one that has just come to it. Between
 * the two, whoever points with a loose hand would pull at the page now and then.
 */
const RESTING_MS = 260
/** So much further away a bent index finger may be, and fingers that have met before they have let go again. */
const BENT = 0.7
const LOOSEN = { pinch: 0.5, grab: 0.43 }
/**
 * Whoever presses twice in a row hardly opens the fingers in between. So a little more than they were apart lately is
 * enough, and a little less presses again. What has been held for a while is only let go by fingers that clearly open.
 */
const LATELY_MS = 500
const PARTS = { fresh: 0.13, held: 0.25, again: 0.08 }
/** Between two quick presses there is sometimes only one picture of open fingers. If it shows them so clearly, it is enough. */
const CLEARLY = 0.2
/** From here on the middle finger is not folded away. */
const LIFTED = 1.06
/** What the fingers do right after they have let go is no click. */
const AFTER_GRAB_MS = 180
/** For how long a pose may be misread while it is held. */
const GAP_MS = 130
/** After a gesture this has to pass before the next. */
const REST_MS = 650
const SWIPE_MS = 420
/**
 * Fingers that close pull the tip away from what it pointed at. So as soon as they are nearer than this part of how far
 * they were apart within that time, the pointer goes back to where it was before, and stays there.
 */
const CLOSING = 0.8
const BEFORE_MS = 500
/** Before: they were nearly as far apart, and the finger did not yet move in the hand faster than this, in windows per second. */
const OPEN = 0.92
const RESTS = 0.15
const BEGINS_MS = 200
/** From there it only goes along with the whole hand, once that has moved so far. No hand stays quite still while it presses. */
const SLIDES = 0.04
/** It follows the tip again once the fingers are open, or after some time without a press. */
const SETTLED_MS = 400
/** The pointer comes back to the finger this fast after something was pressed. */
const RETURN_MS = 160
/** Above this part of the picture, an open hand is a raised one. */
const HIGH = 0.4
/** A hand that moves faster than this, in pictures per second, is on its way somewhere. */
const MOVING = 0.55

const clamp = (n: number) => Math.min(1, Math.max(0, n))
const apart = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y)

const NOWHERE: Point = { x: 0, y: 0 }

/** Something that is only believed once it has stayed the same for a moment. */
function createLatch() {
  let on = false
  let since: number | null = null
  return {
    get on() {
      return on
    },
    /** Neither on nor about to be. */
    get off() {
      return !on && since === null
    },
    set(wanted: boolean, at: number, sure = SURE_MS): boolean {
      if (wanted === on) since = null
      else {
        since ??= at
        if (at - since >= sure) {
          on = wanted
          since = null
        }
      }
      return on
    },
    reset() {
      on = false
      since = null
    },
  }
}

interface Slot {
  shape: Shape | null
  seen: number
  /** Thumb and index finger. */
  pinch: ReturnType<typeof createLatch>
  /** How far apart they were lately, since when they are together, and the most since they have opened a little. */
  gaps: { at: number; gap: number }[]
  since: number
  ajar: number | null
  /** Thumb and middle finger, and when they were last seen apart. */
  grab: ReturnType<typeof createLatch>
  apart: number
}

/** Where the hand pointed, and how. */
interface Aimed {
  at: number
  gap: number
  reach: number
  pointer: Point
  /** Where the hand itself was, and its finger in it. */
  base: Point
  finger: Point
}

const newSlot = (): Slot => ({ shape: null, seen: -Infinity, pinch: createLatch(), gaps: [], since: 0, ajar: null, grab: createLatch(), apart: -Infinity })

export function createReader(options: () => ReaderOptions) {
  const filter = createFilter()
  let slots: [Slot, Slot] = [newSlot(), newSlot()]
  let pointer: Point | null = null
  let shown: Point | null = null
  /** While the fingers close and hold something. `since`: the last moment at which that was needed. */
  let hold: { from: Aimed; slides: boolean; since: number } | null = null
  let past: Aimed[] = []
  let slip: { by: Point; at: number } | null = null
  let pressed = false
  /** Thumb and index finger have to open once before anything can be pressed. A hand may come in with a cup in it. */
  let blocked = true
  let held: { gesture: StillGesture; since: number; last: number; done: boolean } | null = null
  let trail: { x: number; y: number; at: number }[] = []
  let restUntil = 0
  let grip: { size: number; angle: number; middle: Point; turn: number; last: number } | null = null
  /** Where the hand was that pulls at something. Of the palm, because fingers move while they hold. */
  let pull: Point | null = null
  const pulling = createFilter()
  let grabbedAt = -Infinity
  let palm: { center: Point; at: number; speed: number } | null = null

  const place = (at: Point): Point => {
    const { area, reach } = options()
    return {
      x: 0.5 + ((at.x - area.left) / (area.right - area.left) - 0.5) * reach,
      y: 0.5 + ((at.y - area.top) / (area.bottom - area.top) - 0.5) * reach,
    }
  }

  /** Which hand is which. The one that came first leads until it is gone. */
  function follow(shapes: Shape[], at: number) {
    const rest = [...shapes]
    const take = (slot: Slot) => {
      const from = slot.shape
      if (!from || at - slot.seen > LOST_MS || rest.length === 0) return false
      const next = rest.reduce((best, one) => (apart(one.center, from.center) < apart(best.center, from.center) ? one : best))
      if (apart(next.center, from.center) > 0.4) return false
      rest.splice(rest.indexOf(next), 1)
      slot.shape = next
      slot.seen = at
      return true
    }
    slots.forEach(take)
    for (const slot of slots) {
      if (at - slot.seen > LOST_MS) {
        slot.shape = null
        slot.pinch.reset()
        slot.gaps = []
        slot.ajar = null
        slot.grab.reset()
        slot.apart = -Infinity
      }
    }
    if (!slots[0].shape && slots[1].shape) slots = [slots[1], newSlot()]
    for (const slot of slots) {
      const next = slot.shape ? undefined : rest.shift()
      if (next) Object.assign(slot, { shape: next, seen: at })
    }
  }

  /** The last moment before two fingers began to come together. After it, the tip only moved with them. */
  function before(which: 'gap' | 'reach'): Aimed | undefined {
    const most = Math.max(...past.map((one) => one[which]))
    let n = past.findLastIndex((one) => one[which] >= OPEN * most)
    const last = past[n]
    for (; n > 0; n--) {
      const [one, earlier] = [past[n]!, past[n - 1]!]
      if (last!.at - earlier.at > BEGINS_MS || apart(one.finger, earlier.finger) < (RESTS * (one.at - earlier.at)) / 1000) break
    }
    return past[n]
  }

  /** How far the whole hand has moved since then. */
  function moved(from: Aimed, shape: Shape): Point {
    const now = place(shape.base)
    return { x: now.x - from.base.x, y: now.y - from.base.y }
  }

  function holdOn(from: Aimed, shape: Shape, at: number) {
    const by = moved(from, shape)
    const slides = Math.hypot(by.x, by.y) > SLIDES
    hold = { from, slides, since: at }
    pointer = shown = slides ? { x: from.pointer.x + by.x, y: from.pointer.y + by.y } : from.pointer
    filter.reset()
    filter.next(pointer, at - 1, 1)
  }

  /** Where the pointer belongs while fingers close and hold something. */
  function kept(shape: Shape): Point {
    const { from, slides } = hold!
    const by = moved(from, shape)
    if (!slides && Math.hypot(by.x, by.y) > SLIDES) {
      // From here on it goes along, without a jump.
      hold!.slides = true
      hold!.from = { ...from, base: place(shape.base) }
    }
    return hold!.slides && slides ? { x: from.pointer.x + by.x, y: from.pointer.y + by.y } : from.pointer
  }

  function point(shape: Shape, at: number, aiming: boolean) {
    // While fingers close, a hand may look like a sign for a moment. What it pointed at is not forgotten then.
    if (!aiming) return
    const { calm, still } = options()
    const latest = past.at(-1)
    past = past.filter((one) => latest!.at - one.at <= BEFORE_MS)
    const from = !hold && past.length > 0 && shape.gap < CLOSING * Math.max(...past.map((one) => one.gap)) ? before('gap') : undefined
    if (from) holdOn(from, shape, at)
    else if (hold && pressed) hold.since = at
    else if (hold && (shape.gap > OPEN * hold.from.gap || at - hold.since > SETTLED_MS)) {
      const tip = place(shape.tip)
      slip = pointer && { by: { x: pointer.x - tip.x, y: pointer.y - tip.y }, at }
      hold = null
      past = []
    }
    let goal: Point
    if (hold) goal = kept(shape)
    else {
      goal = place(shape.tip)
      const left = slip ? Math.exp(-(at - slip.at) / RETURN_MS) : 0
      if (slip) goal = { x: goal.x + slip.by.x * left, y: goal.y + slip.by.y * left }
      if (left < 0.02) slip = null
    }
    // From 6 beats a second, which follows everything, to half of one.
    const smooth = filter.next(goal, at, 6 * Math.pow(0.5 / 6, clamp(calm)))
    pointer = { x: clamp(smooth.x), y: clamp(smooth.y) }
    const way = shown ? apart(pointer, shown) : Infinity
    if (!shown || way > 1) shown = pointer
    else if (way > still) {
      // It is pulled along behind, so nothing jumps when a movement becomes large enough.
      const part = (way - still) / way
      shown = { x: shown.x + (pointer.x - shown.x) * part, y: shown.y + (pointer.y - shown.y) * part }
    }
    const [tip, base] = [place(shape.tip), place(shape.base)]
    past.push({ at, gap: shape.gap, reach: shape.reach, pointer: shown, base, finger: { x: tip.x - base.x, y: tip.y - base.y } })
  }

  /** Whether thumb and one of the two fingers have come together. The one that came first keeps the thumb. */
  function pinched(slot: Slot, shape: Shape, at: number) {
    const { pinch, grab } = options()
    // Thumb and fingers are together in a fist as well.
    const open = shape.pose !== 'fist'
    // From some sides it is hard to see that two fingers touch. But whoever holds something also bends the index finger.
    const { gap } = shape
    const close = pinch * (1 + BENT * shape.bent)
    slot.gaps = [...slot.gaps.filter((one) => at - one.at <= LATELY_MS), { at, gap }]
    if (gap > close) slot.ajar = null
    else if (slot.ajar !== null) slot.ajar = Math.max(slot.ajar, gap)
    const was = slot.pinch.on
    const least = Math.min(...slot.gaps.map((one) => one.gap))
    const fresh = was && at - slot.since < LATELY_MS
    const together = was
      ? gap < close + pinch * LOOSEN.pinch && gap < least + (fresh ? PARTS.fresh : PARTS.held)
      : gap < close && (slot.ajar === null || gap < slot.ajar - PARTS.again)
    if (slot.pinch.set(open && !slot.grab.on && together, at, fresh && gap > least + CLEARLY ? 0 : SURE_MS) !== was) {
      slot.since = at
      slot.ajar = was && gap <= close ? gap : null
    }
    const { reach, lifted } = shape
    const lets = grab * (1 + LOOSEN.grab)
    if (reach > lets && lifted > LIFTED) slot.apart = at
    // Whoever points rests the thumb on the middle finger, which is folded away.
    const near = slot.grab.on ? reach < lets && lifted > LIFTED - 0.1 : reach < grab && lifted > LIFTED && reach < shape.gap
    slot.grab.set(open && !slot.pinch.on && near, at, slot.grab.on || at - slot.apart < 2 * RESTING_MS ? SURE_MS : RESTING_MS)
  }

  /** The page, or whatever lies there, follows the hand. */
  function drag(shape: Shape, at: number, signs: Sign[]) {
    const { calm, still } = options()
    const smooth = pulling.next(place(shape.center), at, 6 * Math.pow(0.5 / 6, clamp(calm)))
    if (!pull) {
      if (pressed) signs.push({ kind: 'cancel' })
      pressed = false
      pull = smooth
      // The index finger moves a little while the others close.
      const from = past.length > 0 ? before('reach') : undefined
      if (from) holdOn(from, shape, at)
      hold = null
      signs.push({ kind: 'grab', phase: 'start', by: NOWHERE })
    } else if (apart(smooth, pull) > still) {
      signs.push({ kind: 'grab', phase: 'move', by: { x: smooth.x - pull.x, y: smooth.y - pull.y } })
      pull = smooth
    }
  }

  function drop(at: number, signs: Sign[]) {
    if (!pull) return
    signs.push({ kind: 'grab', phase: 'end', by: NOWHERE })
    pull = null
    pulling.reset()
    grabbedAt = at
  }

  function hands(two: [Shape, Shape], aspect: number, signs: Sign[]) {
    const [a, b] = [two[0].grasp, two[1].grasp]
    const [dx, dy] = [(b.x - a.x) * aspect, b.y - a.y]
    const [size, angle] = [Math.max(Math.hypot(dx, dy), 0.02), Math.atan2(dy, dx)]
    const middle = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }
    if (!grip) {
      grip = { size, angle, middle, turn: 0, last: angle }
      if (pressed) signs.push({ kind: 'cancel' })
      pressed = false
      blocked = true
      signs.push({ kind: 'grip', phase: 'start', scale: 1, turn: 0, by: { x: 0, y: 0 } })
      return
    }
    // Counted on past half a turn, instead of jumping to the other side.
    let step = angle - grip.last
    step -= 2 * Math.PI * Math.round(step / (2 * Math.PI))
    grip.turn += step
    grip.last = angle
    const by = { x: middle.x - grip.middle.x, y: middle.y - grip.middle.y }
    signs.push({ kind: 'grip', phase: 'move', scale: size / grip.size, turn: grip.turn, by })
  }

  function letGo(signs: Sign[]) {
    if (grip) signs.push({ kind: 'grip', phase: 'end', scale: 1, turn: grip.turn, by: { x: 0, y: 0 } })
    grip = null
  }

  function still(shape: Shape, at: number, signs: Sign[]): Reading['held'] {
    const { dwell } = options()
    const gesture: StillGesture | null =
      shape.pose === 'fist' ? 'fist' : shape.pose !== 'palm' ? null : shape.upright && shape.center.y < HIGH + 0.12 && shape.tip.y < HIGH - 0.1 ? 'raise' : 'palm'
    const moving = (palm?.speed ?? 0) > MOVING
    if (held && gesture === held.gesture) {
      held.last = at
      if (moving && !held.done) held.since = at
    } else if (!held || at - held.last > GAP_MS) {
      held = gesture && { gesture, since: at, last: at, done: at < restUntil }
    }
    if (!held) return null
    const part = held.done ? 1 : clamp((at - held.since) / dwell)
    if (part >= 1 && !held.done) {
      held.done = true
      restUntil = at + REST_MS
      signs.push({ kind: 'gesture', gesture: held.gesture })
    }
    return held.done ? null : { gesture: held.gesture, part }
  }

  function swipe(shape: Shape, at: number, signs: Sign[]) {
    if (shape.pose === 'two') trail.push({ ...shape.tips, at })
    else if (trail.length > 0 && at - trail.at(-1)!.at > GAP_MS) trail = []
    trail = trail.filter((one) => at - one.at <= SWIPE_MS)
    const [from, to] = [trail[0], trail.at(-1)]
    if (!from || !to || at < restUntil) return
    const [dx, dy] = [to.x - from.x, to.y - from.y]
    if (Math.abs(dx) < options().swipe || Math.abs(dx) < 1.6 * Math.abs(dy)) return
    trail = []
    restUntil = at + REST_MS
    signs.push({ kind: 'gesture', gesture: dx < 0 ? 'swipe_left' : 'swipe_right' })
  }

  return {
    read(seen: readonly SeenHand[], at: number, aspect: number): Reading {
      const signs: Sign[] = []
      const { pinch } = options()
      follow(seen.map((hand) => shapeOf(hand, aspect)), at)
      const [main, other] = slots
      for (const slot of slots) if (slot.shape && slot.seen === at) pinched(slot, slot.shape, at)
      const shape = main.shape
      if (!shape) {
        if (pressed) signs.push({ kind: 'cancel' })
        letGo(signs)
        drop(at, signs)
        filter.reset()
        pointer = shown = hold = slip = held = palm = null
        pressed = false
        blocked = true
        trail = []
        past = []
        return { at, hands: seen.length, pointer: null, aiming: false, closing: 0, pressed, grabbing: false, gripping: false, held: null, signs }
      }
      const both = main.pinch.on && other.shape !== null && other.pinch.on
      let holding: Reading['held'] = null
      let aiming = false
      if (main.seen === at) {
        if (palm) {
          const seconds = Math.max((at - palm.at) / 1000, 0.001)
          palm = { center: shape.center, at, speed: palm.speed * 0.6 + (0.4 * apart(shape.center, palm.center)) / seconds }
        } else palm = { center: shape.center, at, speed: 0 }
        if (both) {
          drop(at, signs)
          hands([shape, other.shape!], aspect, signs)
        } else if (main.grab.on) {
          letGo(signs)
          drag(shape, at, signs)
          point(shape, at, false)
          held = null
          trail = []
        } else {
          letGo(signs)
          drop(at, signs)
          aiming = main.pinch.on || pressed || shape.pose === 'other' || shape.pose === 'palm'
          point(shape, at, aiming)
          if (main.pinch.off) blocked = false
          if (main.pinch.on && !pressed && !blocked && at - grabbedAt > AFTER_GRAB_MS) {
            pressed = true
            signs.push({ kind: 'press' })
          } else if (!main.pinch.on && pressed) {
            pressed = false
            signs.push({ kind: 'release' })
          }
          if (pressed || main.pinch.on) held = null
          else {
            holding = still(shape, at, signs)
            swipe(shape, at, signs)
          }
        }
      }
      const closing = main.pinch.on ? 1 : shape.pose === 'fist' ? 0 : clamp(1 - (shape.gap - pinch) / (pinch * 1.6))
      // A hand that has not pointed yet has a place too, for what is shown beside it.
      const open = place(shape.center)
      const where = shown ?? { x: clamp(open.x), y: clamp(open.y) }
      return { at, hands: seen.length, pointer: where, aiming, closing, pressed, grabbing: pull !== null, gripping: grip !== null, held: holding, signs }
    },
  }
}

export type Reader = ReturnType<typeof createReader>
