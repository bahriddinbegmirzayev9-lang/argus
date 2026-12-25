import { hasExtras } from '../app/extras'
import { create } from 'zustand'
import { api, type Layout, type LayoutText, type SpaceItem } from '../api/client'
import { around, fit, sideBySide, type Rect, type Size } from '../features/spatial/geometry'
import { resource } from './resource'

export type { SpaceItem }
export type SpaceKind = SpaceItem['kind']
export type ItemOf<K extends SpaceKind> = Extract<SpaceItem, { kind: K }>

/** The smallest size in which something can still be used. */
export const LEAST: Record<SpaceKind, Size> = {
  core: { w: 160, h: 160 },
  talk: { w: 300, h: 300 },
  now: { w: 260, h: 160 },
  note: { w: 220, h: 150 },
  source: { w: 280, h: 240 },
  body: { w: 240, h: 260 },
}
/** Only one of these: there is one core, and one conversation is open at a time. */
const SINGLE: readonly SpaceKind[] = ['core', 'talk']
const MOST = 12
/** Each of them is drawn by itself, and a browser can only do that for so many. */
const MOST_BODIES = 4
const KEPT_AS = 'zehn.space'
/** How long things take to go to their places. */
export const SETTLE_MS = 460

type Own<T> = T extends SpaceItem ? Omit<T, 'id' | keyof Rect> : never
export const FRESH: { [K in SpaceKind]: () => Own<ItemOf<K>> } = {
  core: () => ({ kind: 'core' }),
  talk: () => ({ kind: 'talk', conversation_id: null }),
  now: () => ({ kind: 'now' }),
  note: () => ({ kind: 'note', text: '' }),
  source: () => ({ kind: 'source', source_id: null }),
  body: () => ({ kind: 'body', shape: 'cube', body_id: null, yaw: 0.6, pitch: 0.42, roll: 0, zoom: 1 }),
}
const make = (kind: SpaceKind, rect: Rect) =>
  ({ ...FRESH[kind](), ...rect, id: `${kind}-${Math.random().toString(36).slice(2, 10)}` }) as SpaceItem

/** What the first visit and the ready-made beginnings show. The first one is in the middle. */
export const BEGINNINGS = {
  talk: ['core', 'talk', 'now'],
  study: ['core', 'talk', 'source', 'note'],
  shapes: ['core', 'body', 'note'],
} as const satisfies Record<string, readonly SpaceKind[]>
export type Beginning = keyof typeof BEGINNINGS

interface Space {
  /** The size of the area that the places below belong to. Null: nobody has been here yet. */
  area: Size | null
  /** What lies above comes later. */
  items: SpaceItem[]
  /** What was used last. It stands in front, and turns to the viewer. */
  active: string | null
  /** The arrangement that this came from. */
  layoutId: string | null
  /** Things are on the way to new places. */
  settling: boolean
}

const EMPTY: Space = { area: null, items: [], active: null, layoutId: null, settling: false }

function remembered(): Partial<Space> {
  try {
    const { area, items, layoutId } = JSON.parse(localStorage.getItem(KEPT_AS) ?? '{}') as Partial<Space>
    return area && Array.isArray(items) ? { area, items, layoutId: layoutId ?? null } : {}
  } catch {
    return {}
  }
}

export const useSpace = create<Space>()(() => ({ ...EMPTY, ...remembered() }))
export const layouts = resource(api.layouts)
export const bodies = resource(api.bodies)

// Moving something changes it many times a second, so it is only written down when that is over.
let writing: number | undefined
function keep() {
  window.clearTimeout(writing)
  writing = undefined
  const { area, items, layoutId } = useSpace.getState()
  try {
    localStorage.setItem(KEPT_AS, JSON.stringify({ area, items, layoutId }))
  } catch {
    // Without room, only a reload forgets it.
  }
}
useSpace.subscribe((now, before) => {
  if (now.items === before.items && now.area === before.area && now.layoutId === before.layoutId) return
  window.clearTimeout(writing)
  writing = window.setTimeout(keep, 300)
})
window.addEventListener('pagehide', () => {
  if (writing !== undefined) keep()
})

let settled: number | undefined
const settle = () => {
  window.clearTimeout(settled)
  useSpace.setState({ settling: true })
  settled = window.setTimeout(() => useSpace.setState({ settling: false }), SETTLE_MS)
}

export const rectOf = ({ x, y, w, h }: Rect): Rect => ({ x, y, w, h })

/** The same things, where they belong in an area of this size. Nothing is written down by looking at it. */
export function placed({ items, area }: Pick<Space, 'items' | 'area'>, now: Size): SpaceItem[] {
  return area && (area.w !== now.w || area.h !== now.h)
    ? items.map((item) => ({ ...item, ...fit(rectOf(item), area, now, LEAST[item.kind]) }))
    : items
}

/** Changes things as they are seen now. From then on, their places belong to this size of the area. */
function rearrange(now: Size, change: (items: SpaceItem[]) => SpaceItem[]) {
  useSpace.setState((space) => ({ area: now, items: change(placed(space, now)) }))
}

/** Returns what brings back how it was. */
function instead(): () => void {
  const { area, items, layoutId } = useSpace.getState()
  settle()
  return () => {
    settle()
    useSpace.setState({ area, items, layoutId, active: null })
  }
}

export function begin(beginning: Beginning, now: Size): () => void {
  const kinds = (BEGINNINGS[beginning] as readonly SpaceKind[]).filter((kind) => kind !== 'source' || hasExtras())
  const back = instead()
  useSpace.setState({ area: now, items: around(kinds.length, now).map((rect, i) => make(kinds[i]!, rect)), active: null, layoutId: null })
  return back
}

export function canAdd(items: readonly SpaceItem[], kind: SpaceKind): boolean {
  const there = items.filter((item) => item.kind === kind).length
  return items.length < MOST && there < (SINGLE.includes(kind) ? 1 : kind === 'body' ? MOST_BODIES : MOST)
}

export function add(kind: SpaceKind, now: Size): void {
  const { items } = useSpace.getState()
  if (!canAdd(items, kind)) return
  const [w, h] = [Math.max(LEAST[kind].w, Math.min(380, now.w)), Math.max(LEAST[kind].h, Math.min(340, now.h))]
  // Each a little aside, so that one never hides another completely.
  const aside = (items.length % 6) * 28
  const item = make(kind, { x: Math.max(0, Math.round((now.w - w) / 2) - 60 + aside), y: Math.max(0, Math.round((now.h - h) / 2) - 50 + aside), w, h })
  rearrange(now, (all) => [...all, item])
  useSpace.setState({ active: item.id })
}

/** Returns what brings it back. */
export function close(id: string): () => void {
  const { items, area } = useSpace.getState()
  const at = items.findIndex((item) => item.id === id)
  const gone = items[at]
  useSpace.setState((space) => ({ items: space.items.filter((item) => item.id !== id), active: space.active === id ? null : space.active }))
  return () => {
    if (!gone || !area) return
    useSpace.setState((space) => {
      if (space.items.some((item) => item.id === id) || !canAdd(space.items, gone.kind)) return space
      const back = space.area ? { ...gone, ...fit(rectOf(gone), area, space.area, LEAST[gone.kind]) } : gone
      return { items: space.items.toSpliced(at, 0, back), active: id }
    })
  }
}

export function front(id: string | null): void {
  const { active, items } = useSpace.getState()
  if (active === id && (id === null || items.at(-1)?.id === id)) return
  const one = items.find((item) => item.id === id)
  useSpace.setState({ active: id, items: one ? [...items.filter((item) => item !== one), one] : items })
}

export function place(id: string, rect: Rect, now: Size): void {
  rearrange(now, (items) => items.map((item) => (item.id === id ? { ...item, ...rectOf(rect) } : item)))
}

/** Changes what something shows, not where it is. */
export function alter<K extends SpaceKind>({ id }: ItemOf<K>, change: (now: ItemOf<K>) => Partial<Own<ItemOf<K>>>): void {
  useSpace.setState(({ items }) => ({
    items: items.map((one) => (one.id === id ? ({ ...one, ...change(one as ItemOf<K>) } as SpaceItem) : one)),
  }))
}

/** Whether two states of something show the same, wherever they are. */
export const showsSame = (one: SpaceItem, other: SpaceItem): boolean =>
  Object.entries(one).every(([name, value]) => 'xywh'.includes(name) || value === (other as Record<string, unknown>)[name])

export function arrange(how: 'around' | 'side', now: Size): void {
  settle()
  rearrange(now, (items) => {
    // The core first, and the rest from left to right, so that nobody has to look for it afterwards.
    const order = [...items].sort((a, b) => Number(b.kind === 'core') - Number(a.kind === 'core') || a.x - b.x || a.y - b.y)
    const rects = how === 'side' ? sideBySide(order.length, now) : around(order.length, now)
    if (how === 'around') {
      // What stands on the right goes to the right.
      const [first, ...rest] = order
      const half = Math.floor(rest.length / 2)
      const [left, right] = [rest.slice(0, half), rest.slice(half)]
      order.length = 0
      if (first) order.push(first)
      for (let i = 0; i < right.length; i++) order.push(...[right[i], left[i]].filter((one) => one !== undefined))
    }
    return items.map((item) => ({ ...item, ...rects[order.indexOf(item)]! }))
  })
}

// Arrangements that were given a name

const textOf = (name: string, { area, items }: Space): LayoutText => ({ name, width: area!.w, height: area!.h, items })

/** Whether something is different from the arrangement that was kept. What was used last does not count. */
export function differs({ area, items }: Pick<Space, 'area' | 'items'>, layout: Layout): boolean {
  const plain = (all: readonly SpaceItem[]) =>
    JSON.stringify([...all].sort((a, b) => (a.id < b.id ? -1 : 1)).map((item) => Object.entries(item).sort(([a], [b]) => (a < b ? -1 : 1))))
  return !area || area.w !== layout.width || area.h !== layout.height
    ? plain(placed({ items, area }, { w: layout.width, h: layout.height })) !== plain(layout.items)
    : plain(items) !== plain(layout.items)
}

export function load({ id, width, height, items }: Layout): () => void {
  const back = instead()
  useSpace.setState({ area: { w: width, h: height }, items, layoutId: id, active: null })
  return back
}

export async function keepAs(name: string): Promise<void> {
  const layout = await layouts.alter(api.addLayout(textOf(name, useSpace.getState())))
  useSpace.setState({ layoutId: layout.id })
}

export const keepAgain = (layout: Layout, name = layout.name) =>
  layouts.alter(api.changeLayout(layout.id, textOf(name, useSpace.getState())))

export async function rename(layout: Layout, name: string): Promise<void> {
  const { width, height, items } = layout
  await layouts.alter(api.changeLayout(layout.id, { name, width, height, items }))
}

export async function forget(layout: Layout): Promise<void> {
  await layouts.alter(api.removeLayout(layout.id))
  if (useSpace.getState().layoutId === layout.id) useSpace.setState({ layoutId: null })
}
