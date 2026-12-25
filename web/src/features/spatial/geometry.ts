/** Where things are in the workspace, as plain calculations. Lengths are pixels of the area. */

export interface Size {
  w: number
  h: number
}
export interface Rect extends Size {
  /** The upper left corner. */
  x: number
  y: number
}
export interface Point {
  x: number
  y: number
}
/** Lines that something has come to rest at while it was moved. */
export interface Guides {
  x: number | null
  y: number | null
}

export const GAP = 12
/** How much larger than the core its ring is. */
const RING = { x: 1.42, y: 1.12 }
/** The least room for the threads between the ring and what hangs on it. */
const THREADS = 44
/** Closer than this, an edge is drawn to another one. */
const NEAR = 9

export const between = (value: number, least: number, most: number) => Math.max(least, Math.min(Math.max(least, most), value))
const whole = ({ x, y, w, h }: Rect): Rect => ({ x: Math.round(x), y: Math.round(y), w: Math.round(w), h: Math.round(h) })
export const middle = ({ x, y, w, h }: Rect): Point => ({ x: x + w / 2, y: y + h / 2 })

/** Nothing is larger than the area, smaller than it can be used, or out of reach. */
export function inside(rect: Rect, area: Size, least: Size): Rect {
  const w = between(rect.w, Math.min(least.w, area.w), area.w)
  const h = between(rect.h, Math.min(least.h, area.h), area.h)
  return whole({ w, h, x: between(rect.x, 0, area.w - w), y: between(rect.y, 0, area.h - h) })
}

/** Where something belongs in an area of another size. In the same size it stays exactly where it was. */
export function fit(rect: Rect, from: Size, to: Size, least: Size): Rect {
  if (from.w === to.w && from.h === to.h) return rect
  const [kx, ky] = [to.w / from.w, to.h / from.h]
  const w = between(rect.w * kx, least.w, to.w)
  const h = between(rect.h * ky, least.h, to.h)
  const { x, y } = middle(rect)
  return inside({ x: x * kx - w / 2, y: y * ky - h / 2, w, h }, to, least)
}

/** The nearest of some places, if it is near enough. */
function nearest(value: number, places: readonly (readonly [place: number, line: number])[]) {
  let best: readonly [number, number] | null = null
  for (const one of places) {
    if (Math.abs(one[0] - value) <= NEAR && (!best || Math.abs(one[0] - value) < Math.abs(best[0] - value))) best = one
  }
  return best
}

/** Moves something, and lets it come to rest beside what is already there. */
export function moved(rect: Rect, by: Point, area: Size, others: readonly Rect[]): { rect: Rect; guides: Guides } {
  const to = { ...rect, x: rect.x + by.x, y: rect.y + by.y }
  const along = (at: number, long: number, room: number, from: 'x' | 'y', size: 'w' | 'h') =>
    nearest(at, [
      [0, 0],
      [room - long, room],
      [(room - long) / 2, room / 2],
      ...others.flatMap((other) => {
        const [begin, end] = [other[from], other[from] + other[size]]
        return [
          [begin, begin],
          [end - long, end],
          [end + GAP, end + GAP],
          [begin - GAP - long, begin - GAP],
        ] as const
      }),
    ])
  const x = along(to.x, rect.w, area.w, 'x', 'w')
  const y = along(to.y, rect.h, area.h, 'y', 'h')
  return {
    rect: inside({ ...to, x: x ? x[0] : to.x, y: y ? y[0] : to.y }, area, rect),
    guides: { x: x ? x[1] : null, y: y ? y[1] : null },
  }
}

export const EDGES = ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw'] as const
export type Edge = (typeof EDGES)[number]

/** Pulls at an edge or a corner. The opposite one stays where it is. */
export function stretched(rect: Rect, edge: Edge, by: Point, area: Size, least: Size): Rect {
  let { x, y, w, h } = rect
  if (edge.includes('e')) w = between(w + by.x, least.w, area.w - x)
  if (edge.includes('s')) h = between(h + by.y, least.h, area.h - y)
  if (edge.includes('w')) {
    const right = x + w
    x = between(x + by.x, 0, right - least.w)
    w = right - x
  }
  if (edge.includes('n')) {
    const bottom = y + h
    y = between(y + by.y, 0, bottom - least.h)
    h = bottom - y
  }
  return whole({ x, y, w, h })
}

/** Two hands pull at it: larger or smaller around its middle, and moved. */
export function pulled(rect: Rect, scale: number, by: Point, area: Size, least: Size): Rect {
  const at = middle(rect)
  const w = between(rect.w * scale, least.w, area.w)
  const h = between(rect.h * scale, least.h, area.h)
  return inside({ x: at.x + by.x - w / 2, y: at.y + by.y - h / 2, w, h }, area, least)
}

/** The first thing is in the middle, the others stand to the right and to the left of it in turn. */
export function around(count: number, area: Size): Rect[] {
  if (count === 0) return []
  const sides = [[], []] as [number[], number[]]
  for (let i = 1; i < count; i++) sides[(i - 1) % 2]!.push(i)
  const taken = sides.filter((side) => side.length > 0).length
  const width = between(area.w * (taken === 1 ? 0.36 : 0.27), Math.min(260, area.w / 2), 480)
  const room = area.w - taken * width
  // Its ring is seen as a whole, with the threads that go out from it. In a narrow window, the core matters more.
  const core = between((room - 2 * THREADS) / RING.x, Math.min(room * 0.75, 300), (area.h * 0.96) / RING.y)
  const places: Rect[] = []
  // With things on one side only, the middle moves to the other.
  places[0] = whole({ x: (room - core) / 2 + (taken === 2 ? width : 0), y: (area.h - core) / 2, w: core, h: core })
  sides.forEach((side, left) => {
    const height = (area.h - GAP * (side.length - 1)) / side.length
    side.forEach((i, row) => {
      places[i] = whole({ x: left ? 0 : area.w - width, y: row * (height + GAP), w: width, h: height })
    })
  })
  return places
}

/** All of them beside each other, in rows of equal height. */
export function sideBySide(count: number, area: Size): Rect[] {
  if (count === 0) return []
  const wide = Math.max(1, Math.min(count, Math.floor(area.w / 320)))
  const columns = Math.min(wide, Math.ceil(Math.sqrt((count * area.w) / area.h / 1.15)))
  const rows = Math.ceil(count / columns)
  const h = (area.h - GAP * (rows - 1)) / rows
  return Array.from({ length: count }, (_, i) => {
    const row = Math.floor(i / columns)
    const inRow = row === rows - 1 ? count - row * columns : columns
    const w = (area.w - GAP * (inRow - 1)) / inRow
    return whole({ x: (i % columns) * (w + GAP), y: row * (h + GAP), w, h })
  })
}

/** How something stands in the space: what is at the side is turned towards the middle, and a little further away. */
export function depth(rect: Rect, area: Size): { turn: number; back: number } {
  const aside = between((2 * middle(rect).x) / area.w - 1, -1, 1)
  return { turn: Math.round(-aside * 90) / 10, back: Math.round(Math.abs(aside) * 46) }
}

export interface Ring {
  cx: number
  cy: number
  rx: number
  ry: number
}

/** The graduated ring on which everything hangs. It goes around the core. */
export function ringOf(core: Rect): Ring {
  const at = middle(core)
  const size = Math.min(core.w, core.h) / 2
  return { cx: at.x, cy: at.y, rx: size * RING.x, ry: size * RING.y }
}

/** The thread from the ring to something: it leaves in its direction, and ends at its edge. Null if it is too close. */
export function thread(ring: Ring, rect: Rect): { from: Point; to: Point } | null {
  const at = middle(rect)
  const [dx, dy] = [at.x - ring.cx, at.y - ring.cy]
  const far = Math.hypot(dx, dy)
  if (far < 1) return null
  const out = 1 / Math.hypot(dx / ring.rx, dy / ring.ry)
  const from = { x: ring.cx + dx * out, y: ring.cy + dy * out }
  const reach = Math.min(dx ? rect.w / 2 / Math.abs(dx) : Infinity, dy ? rect.h / 2 / Math.abs(dy) : Infinity)
  const to = { x: at.x - dx * reach, y: at.y - dy * reach }
  return 1 - reach > out ? { from, to } : null
}
