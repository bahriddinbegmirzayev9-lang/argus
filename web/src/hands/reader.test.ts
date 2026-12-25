import { ASPECT, handAt } from '../testing/hand'
import { createFilter } from './filter'
import { createReader, type Reading, type ReaderOptions, type Sign } from './reader'
import { shapeOf, type SeenHand } from './shape'

const OPTIONS: ReaderOptions = {
  area: { left: 0.2, top: 0.2, right: 0.8, bottom: 0.7 },
  reach: 1, calm: 0, still: 0, pinch: 0.3, grab: 0.42, dwell: 500, swipe: 0.2,
}
const FRAME = 33

/** Plays pictures one after another, as a camera delivers them. */
function play(options: Partial<ReaderOptions> = {}) {
  const reader = createReader(() => ({ ...OPTIONS, ...options }))
  let at = 1000
  const signs: Sign[] = []
  let last: Reading
  const show = (hands: SeenHand[], times = 1) => {
    for (let i = 0; i < times; i++) {
      last = reader.read(hands, (at += FRAME), ASPECT)
      signs.push(...last.signs)
    }
    return last
  }
  /** What happened since it was asked the last time. */
  const said = () =>
    signs.splice(0).map((sign) => (sign.kind === 'gesture' ? sign.gesture : sign.kind === 'grip' || sign.kind === 'grab' ? `${sign.kind} ${sign.phase}` : sign.kind))
  return { show, said, signs, move: (from: number, to: number, steps: number, make: (x: number) => SeenHand[]) => {
    for (let i = 1; i <= steps; i++) show(make(from + ((to - from) * i) / steps))
    return last
  } }
}

describe('the shape of a hand', () => {
  it('is told apart by its fingers', () => {
    const pose = (drawn: Parameters<typeof handAt>[0]) => shapeOf(handAt(drawn), ASPECT).pose
    const at = { x: 0.5, y: 0.4 }
    expect(pose({ at, pose: 'palm' })).toBe('palm')
    expect(pose({ at, pose: 'fist' })).toBe('fist')
    expect(pose({ at, pose: 'two' })).toBe('two')
    expect(pose({ at })).toBe('other')
    expect(pose({ at, gap: 0.05 })).toBe('other')
  })

  it('does not depend on how far away the hand is', () => {
    const gaps = [0.12, 0.3, 0.5].map((size) => shapeOf(handAt({ at: { x: 0.5, y: 0.5 }, size, gap: 0.4 }), ASPECT).gap)
    expect(Math.max(...gaps) - Math.min(...gaps)).toBeLessThan(0.01)
  })
})

describe('pointing', () => {
  it('covers the window with the comfortable part of the picture, as in a mirror', () => {
    const { show } = play()
    expect(show([handAt({ at: { x: 0.2, y: 0.2 } })], 20).pointer).toEqual({ x: expect.closeTo(0, 1), y: expect.closeTo(0, 1) })
    expect(show([handAt({ at: { x: 0.8, y: 0.7 } })], 40).pointer).toEqual({ x: expect.closeTo(1, 1), y: expect.closeTo(1, 1) })
    // Beyond it, the pointer stays at the edge.
    expect(show([handAt({ at: { x: 0.95, y: 0.9 } })], 20).pointer).toEqual({ x: 1, y: 1 })
  })

  it('goes further for the same movement if the user wants it to', () => {
    const at = { x: 0.6, y: 0.45 }
    const [usual, far] = [1, 1.5].map((reach) => play({ reach }).show([handAt({ at })], 30).pointer!.x)
    expect(far! - 0.5).toBeCloseTo((usual! - 0.5) * 1.5, 2)
  })

  it('stays where it is while the hand only trembles', () => {
    const { show } = play({ calm: 0.6, still: 0.01 })
    const start = show([handAt({ at: { x: 0.5, y: 0.45 } })], 20).pointer!
    for (let i = 0; i < 60; i++) {
      const { pointer } = show([handAt({ at: { x: 0.5 + 0.004 * Math.sin(i * 2.4), y: 0.45 + 0.004 * Math.cos(i * 1.9) } })])
      expect(pointer).toEqual(start)
    }
  })

  it('smooths what is slow, and lets through what is fast', () => {
    const filter = createFilter()
    filter.next({ x: 0, y: 0 }, 0, 1)
    const slow = filter.next({ x: 0.01, y: 0 }, 33, 1).x / 0.01
    const other = createFilter()
    other.next({ x: 0, y: 0 }, 0, 1)
    const fast = other.next({ x: 1, y: 0 }, 33, 1).x
    expect(fast).toBeGreaterThan(slow * 2)
  })
})

describe('pressing', () => {
  const at = { x: 0.5, y: 0.45 }

  it('happens where the finger pointed before it bent', () => {
    const { show, said, move } = play()
    const aimed = show([handAt({ at })], 25).pointer!
    let furthest = 0
    move(1, 0.1, 8, (gap) => [handAt({ at, gap })])
    for (let i = 0; i < 6; i++) {
      const { pointer } = show([handAt({ at, gap: 0.1 })])
      furthest = Math.max(furthest, Math.hypot(pointer!.x - aimed.x, pointer!.y - aimed.y))
    }
    expect(said()).toEqual(['press'])
    // The tip itself has moved by a third of the window.
    expect(furthest).toBeLessThan(0.002)
    move(0.1, 1, 8, (gap) => [handAt({ at, gap })])
    expect(said()).toEqual(['release'])
    // Afterwards the pointer is at the finger again.
    expect(show([handAt({ at })], 40).pointer!.x).toBeCloseTo(aimed.x, 1)
  })

  it('happens exactly there although no hand stays quite still meanwhile', () => {
    const { show, said, move } = play()
    const aimed = show([handAt({ at })], 25).pointer!
    // The whole hand goes down by a hundredth of the picture while it presses, twice in a row.
    let n = 0
    const sinking = (gap: number) => [handAt({ at: { x: at.x, y: at.y + 0.0005 * n++ }, gap })]
    for (let i = 0; i < 2; i++) {
      move(0.6, 0.1, 4, sinking)
      expect(show(sinking(0.1), 2).pointer).toEqual({ x: expect.closeTo(aimed.x, 2), y: expect.closeTo(aimed.y, 2) })
      move(0.1, 0.6, 4, sinking)
    }
    expect(said()).toEqual(['press', 'release', 'press', 'release'])
  })

  it('understands two quick presses between which the fingers hardly open', () => {
    const { show, said } = play()
    const aimed = show([handAt({ at })], 25).pointer!
    show([handAt({ at, gap: 0.1 })], 4)
    show([handAt({ at, gap: 0.32 })], 3)
    const second = show([handAt({ at, gap: 0.1 })], 4)
    expect(said()).toEqual(['press', 'release', 'press'])
    expect(second.pointer).toEqual({ x: expect.closeTo(aimed.x, 5), y: expect.closeTo(aimed.y, 5) })
    show([handAt({ at })], 4)
    expect(said()).toEqual(['release'])
  })

  it('does not press again only because the fingers stay a little open', () => {
    const { show, said } = play()
    show([handAt({ at })], 10)
    show([handAt({ at, gap: 0.1 })], 4)
    show([handAt({ at, gap: 0.32 })], 40)
    expect(said()).toEqual(['press', 'release'])
  })

  it('lets the pointer go along once the whole hand moves, and does not jump then', () => {
    const { show, move } = play()
    show([handAt({ at })], 25)
    move(1, 0.1, 6, (gap) => [handAt({ at, gap })])
    let last = show([handAt({ at, gap: 0.1 })], 4).pointer!
    const from = last
    let widest = 0
    move(0.5, 0.65, 30, (x) => {
      const hand = [handAt({ at: { x, y: at.y }, gap: 0.1 })]
      const { pointer } = show(hand)
      widest = Math.max(widest, Math.hypot(pointer!.x - last.x, pointer!.y - last.y))
      last = pointer!
      return hand
    })
    // The hand itself goes 0.0083 of the window in each picture, and 0.25 in all.
    expect(widest).toBeLessThan(0.013)
    expect(last.x - from.x).toBeGreaterThan(0.18)
  })

  it('needs more than one picture, so a mistake of the camera does nothing', () => {
    const { show, said } = play()
    show([handAt({ at })], 10)
    show([handAt({ at, gap: 0.05 })])
    show([handAt({ at })], 10)
    expect(said()).toEqual([])
  })

  it('holds on while the hand moves, also when the fingers open a little', () => {
    const { show, said, move } = play()
    show([handAt({ at, gap: 0.6 })], 10)
    show([handAt({ at, gap: 0.1 })], 20)
    const from = show([handAt({ at, gap: 0.1 })]).pointer!.x
    const to = move(0.5, 0.65, 20, (x) => [handAt({ at: { x, y: 0.45 }, gap: 0.3 })]).pointer!.x
    // It has moved a quarter of the window. The first bit of it does not count.
    expect(to - from).toBeGreaterThan(0.18)
    expect(said()).toEqual(['press'])
    show([handAt({ at: { x: 0.65, y: 0.45 }, gap: 0.8 })], 4)
    expect(said()).toEqual(['release'])
  })

  it('is taken back when the hand disappears', () => {
    const { show, said } = play()
    show([handAt({ at })], 3)
    show([handAt({ at, gap: 0.1 })], 5)
    // It may be missing for a moment.
    show([], 5)
    show([handAt({ at, gap: 0.1 })], 5)
    expect(said()).toEqual(['press'])
    expect(show([], 12).pointer).toBeNull()
    expect(said()).toEqual(['cancel'])
  })

  it('needs fingers that were open before: a hand may come in with something between them', () => {
    const { show, said } = play()
    show([handAt({ at, gap: 0.1 })], 30)
    expect(said()).toEqual([])
    show([handAt({ at })], 5)
    show([handAt({ at, gap: 0.1 })], 5)
    expect(said()).toEqual(['press'])
  })

  it('does not depend on the side from which the camera sees the hand', () => {
    // The same hand, turned away until its fingers seem to lie on top of each other.
    const turned = (gap: number): SeenHand => {
      const hand = handAt({ at, gap })
      return { ...hand, points: hand.points.map(({ x, y, z }) => ({ x: 0.5 + (x - 0.5) * 0.2, y, z })) }
    }
    const { show, said } = play()
    show([turned(1)], 20)
    expect(said()).toEqual([])
    show([turned(0.1)], 5)
    show([turned(1)], 5)
    expect(said()).toEqual(['press', 'release'])
  })

  it('does not happen with a fist', () => {
    const { show, said } = play({ dwell: 5000 })
    show([handAt({ at })], 5)
    show([handAt({ at, pose: 'fist' })], 30)
    expect(said()).toEqual([])
  })
})

describe('thumb and middle finger', () => {
  const at = { x: 0.5, y: 0.45 }

  it('take hold of what lies there, pull it along and let it go', () => {
    const { show, said, signs, move } = play()
    const aimed = show([handAt({ at, reach: 0.9 })], 20).pointer!
    expect(show([handAt({ at, reach: 0.1 })], 4)).toMatchObject({ grabbing: true, pressed: false, aiming: false })
    expect(said()).toEqual(['grab start'])
    move(0.45, 0.3, 12, (y) => [handAt({ at: { x: 0.5, y }, reach: 0.1 })])
    const way = signs.reduce((sum, sign) => (sign.kind === 'grab' ? { x: sum.x + sign.by.x, y: sum.y + sign.by.y } : sum), { x: 0, y: 0 })
    // The area is half as high as the picture, so the window has moved twice as far as the hand.
    expect(way.y).toBeCloseTo(-0.3, 1)
    expect(way.x).toBeCloseTo(0, 2)
    // Meanwhile the pointer stays above what is pulled.
    expect(show([handAt({ at: { x: 0.5, y: 0.3 }, reach: 0.1 })]).pointer!.y).toBeCloseTo(aimed.y, 1)
    said()
    expect(show([handAt({ at: { x: 0.5, y: 0.3 }, reach: 0.9 })], 4).grabbing).toBe(false)
    expect(said().filter((one) => one !== 'grab move')).toEqual(['grab end'])
  })

  it('do nothing while the thumb only rests on a finger that is folded away', () => {
    const { show, said } = play()
    show([handAt({ at, gap: 0.9 })], 40)
    expect(said()).toEqual([])
  })

  it('take hold later if they were together from the beginning', () => {
    const { show, said } = play()
    show([handAt({ at, reach: 0.1 })], 6)
    expect(said()).toEqual([])
    show([handAt({ at, reach: 0.1 })], 6)
    expect(said()).toEqual(['grab start'])
  })

  it('do not take away what thumb and index finger hold', () => {
    const { show, said } = play()
    show([handAt({ at })], 10)
    show([handAt({ at, gap: 0.1 })], 5)
    show([handAt({ at, gap: 0.1, reach: 0.1 })], 5)
    expect(said().filter((one) => one.startsWith('grab'))).toEqual([])
  })

  it('let go when the hand is gone', () => {
    const { show, said } = play()
    show([handAt({ at, reach: 0.9 })], 10)
    show([handAt({ at, reach: 0.1 })], 5)
    show([], 12)
    expect(said()).toEqual(['grab start', 'grab end'])
  })
})

describe('gestures', () => {
  const low = { x: 0.5, y: 0.55 }

  it('count once they were held, and only once', () => {
    const { show, said } = play()
    const begun = show([handAt({ at: low, pose: 'palm' })], 8)
    expect(begun.held).toEqual({ gesture: 'palm', part: expect.closeTo(0.46, 1) })
    expect(said()).toEqual([])
    show([handAt({ at: low, pose: 'palm' })], 60)
    expect(said()).toEqual(['palm'])
    show([handAt({ at: low })], 20)
    show([handAt({ at: low, pose: 'palm' })], 30)
    expect(said()).toEqual(['palm'])
  })

  it('survive a picture that was misread, but no hand that is on its way', () => {
    const { show, said } = play()
    show([handAt({ at: low, pose: 'fist' })], 10)
    show([handAt({ at: low })], 2)
    show([handAt({ at: low, pose: 'fist' })], 10)
    expect(said()).toEqual(['fist'])
    const other = play()
    other.move(0.1, 0.9, 24, (x) => [handAt({ at: { x, y: 0.55 }, pose: 'palm' })])
    expect(other.said()).toEqual([])
  })

  it('tell a raised hand from an open one', () => {
    const { show, said } = play()
    show([handAt({ at: { x: 0.5, y: 0.08 }, pose: 'palm' })], 30)
    expect(said()).toEqual(['raise'])
  })

  it('see two fingers that move to the side', () => {
    const { show, said, move } = play()
    move(0.7, 0.35, 8, (x) => [handAt({ at: { x, y: 0.4 }, pose: 'two' })])
    expect(said()).toEqual(['swipe_left'])
    show([handAt({ at: { x: 0.35, y: 0.4 }, pose: 'two' })], 30)
    move(0.35, 0.7, 8, (x) => [handAt({ at: { x, y: 0.4 }, pose: 'two' })])
    expect(said()).toEqual(['swipe_right'])
    // Slowly, it is no swipe.
    show([handAt({ at: { x: 0.7, y: 0.4 }, pose: 'two' })], 30)
    move(0.7, 0.35, 90, (x) => [handAt({ at: { x, y: 0.4 }, pose: 'two' })])
    expect(said()).toEqual([])
  })
})

describe('both hands', () => {
  const pair = (half: number, turn = 0, gap = 0.1) =>
    [-1, 1].map((side) =>
      handAt({ at: { x: 0.5 + (side * half * Math.cos(turn)) / ASPECT, y: 0.45 + side * half * Math.sin(turn) }, size: 0.16, gap }),
    )

  it('pull something larger and turn it', () => {
    const { show, said, signs, move } = play()
    show(pair(0.2, 0, 0.9), 5)
    show(pair(0.2), 6)
    expect(said().slice(0, 2)).toEqual(['grip start', 'grip move'])
    move(0.2, 0.4, 10, (half) => pair(half))
    const pulled = signs.at(-1)!
    expect(pulled.kind === 'grip' && pulled.scale).toBeCloseTo(2, 1)
    move(0, 1.2, 12, (turn) => pair(0.4, turn))
    const turned = signs.at(-1)!
    expect(turned.kind === 'grip' && turned.turn).toBeCloseTo(1.2, 1)
    said()
    // Letting go with one hand presses nothing.
    const [left] = pair(0.4, 1.2)
    show([left!, pair(0.4, 1.2, 0.9)[1]!], 6)
    expect(said().filter((one) => one !== 'grip move')).toEqual(['grip end'])
    show([left!], 20)
    expect(said()).toEqual([])
  })
})
