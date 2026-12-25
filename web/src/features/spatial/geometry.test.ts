import { around, depth, fit, inside, middle, moved, pulled, ringOf, sideBySide, stretched, thread, type Rect } from './geometry'

const AREA = { w: 1200, h: 700 }
const LEAST = { w: 280, h: 200 }
const rect = (x: number, y: number, w = 400, h = 300): Rect => ({ x, y, w, h })
const crosses = (a: Rect, b: Rect) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h
const within = ({ x, y, w, h }: Rect, area = AREA) => x >= 0 && y >= 0 && x + w <= area.w && y + h <= area.h

describe('another size of the window', () => {
  it('changes nothing when it is the same', () => {
    const odd = rect(13, 17, 333, 277)
    expect(fit(odd, AREA, AREA, LEAST)).toBe(odd)
  })
  it('keeps the order of things, and everything within reach', () => {
    const small = { w: 640, h: 480 }
    const [left, right] = [fit(rect(0, 0), AREA, small, LEAST), fit(rect(800, 400), AREA, small, LEAST)]
    expect(within(left, small) && within(right, small)).toBe(true)
    expect(middle(left).x).toBeLessThan(middle(right).x)
    expect(left.w).toBeGreaterThanOrEqual(LEAST.w)
  })
  it('never makes something larger than a window that is very small', () => {
    expect(inside(rect(900, 900), { w: 200, h: 150 }, LEAST)).toEqual({ x: 0, y: 0, w: 200, h: 150 })
  })
})

describe('moving', () => {
  it('stays within the area', () => {
    expect(moved(rect(0, 0), { x: -500, y: 5000 }, AREA, []).rect).toEqual(rect(0, 400))
  })
  it('comes to rest at an edge, in the middle, and beside something', () => {
    expect(moved(rect(100, 100), { x: -95, y: 97 }, AREA, [])).toEqual({ rect: rect(0, 200), guides: { x: 0, y: 350 } })
    const beside = moved(rect(100, 90), { x: 316, y: 0 }, AREA, [rect(0, 90)])
    expect(beside).toEqual({ rect: rect(412, 90), guides: { x: 412, y: 90 } })
  })
  it('goes freely where nothing is near', () => {
    expect(moved(rect(100, 100), { x: 50, y: 30 }, AREA, [])).toEqual({ rect: rect(150, 130), guides: { x: null, y: null } })
  })
})

describe('pulling at an edge', () => {
  it('leaves the opposite one where it is', () => {
    expect(stretched(rect(100, 100), 'se', { x: 50, y: 20 }, AREA, LEAST)).toEqual(rect(100, 100, 450, 320))
    expect(stretched(rect(100, 100), 'nw', { x: 50, y: 20 }, AREA, LEAST)).toEqual(rect(150, 120, 350, 280))
  })
  it('stops at the smallest size and at the end of the area', () => {
    expect(stretched(rect(100, 100), 'w', { x: 900, y: 0 }, AREA, LEAST)).toEqual(rect(220, 100, 280, 300))
    expect(stretched(rect(100, 100), 'e', { x: 9000, y: 0 }, AREA, LEAST)).toEqual(rect(100, 100, 1100, 300))
  })
  it('works with two hands around the middle', () => {
    expect(pulled(rect(400, 200), 1.5, { x: 0, y: 0 }, AREA, LEAST)).toEqual(rect(300, 125, 600, 450))
    expect(pulled(rect(400, 200), 0.1, { x: 0, y: 0 }, AREA, LEAST)).toEqual(rect(460, 250, 280, 200))
  })
})

describe('arranging', () => {
  for (const [name, arrange] of [['around the core', around], ['side by side', sideBySide]] as const) {
    it(`${name}: nothing covers anything else`, () => {
      for (const area of [AREA, { w: 900, h: 800 }, { w: 1800, h: 900 }]) {
        for (let count = 0; count <= 9; count++) {
          const places = arrange(count, area)
          expect(places).toHaveLength(count)
          expect(places.every((place) => within(place, area))).toBe(true)
          expect(places.some((a, i) => places.some((b, j) => i < j && crosses(a, b))), `${count} in ${area.w}`).toBe(false)
        }
      }
    })
  }
})

describe('the space', () => {
  it('turns what is at the side towards the middle', () => {
    expect(depth(rect(400, 0), AREA)).toEqual({ turn: -0, back: 0 })
    expect(depth(rect(800, 0), AREA).turn).toBeLessThan(0)
    expect(depth(rect(0, 0), AREA).turn).toBeGreaterThan(0)
  })
  it('ties things to the ring, unless they lie on it', () => {
    const ring = ringOf(rect(450, 200, 300, 300))
    const tie = thread(ring, rect(900, 250, 300, 200))!
    expect(tie.from).toEqual({ x: 813, y: 350 })
    expect(tie.to).toEqual({ x: 900, y: 350 })
    expect(thread(ring, rect(460, 210, 280, 280))).toBeNull()
  })
})
