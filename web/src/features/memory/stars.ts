import type { Category, Importance, Memory } from '../../api/client'

/** The parts of the sky, clockwise from the top. They never move, so a memory is found where it was before. */
export const SKY = ['preference', 'person', 'project', 'procedure', 'reference', 'summary'] as const satisfies readonly Category[]

export const SIZE: Record<Importance, number> = { high: 5.4, normal: 3.7, low: 2.6 }

const MINUTE = 60_000
const DAY = 86_400_000
export const RINGS = [
  ['minute', MINUTE],
  ['ten', 10 * MINUTE],
  ['hour', 60 * MINUTE],
  ['day', DAY],
  ['week', 7 * DAY],
  ['month', 30 * DAY],
  ['year', 365 * DAY],
  ['decade', 3650 * DAY],
] as const
export type Ring = (typeof RINGS)[number][0]

/** The first memories are minutes old. With a smaller sky they would all stand at its edge. */
const SMALLEST_SKY = 2
const SHOWN_RINGS = 3

/** The rings that show how old the memories are, from the inside out. The last one holds the oldest. */
export function ringsFor(oldest: number): (typeof RINGS)[number][] {
  const found = RINGS.findIndex(([, age]) => oldest <= age)
  const last = Math.max(SMALLEST_SKY, found === -1 ? RINGS.length - 1 : found)
  return RINGS.slice(last + 1 - SHOWN_RINGS, last + 1)
}

/** How far out a memory of this age stands: 0 is now, 1 is the outermost ring. Rings have equal distances. */
export function distance(age: number, rings: readonly (typeof RINGS)[number][]): number {
  const place = rings.findIndex(([, limit]) => age <= limit)
  if (place === -1) return 1
  const outer = rings[place]![1]
  const inner = rings[place - 1]?.[1]
  const between = inner ? Math.log(age / inner) / Math.log(outer / inner) : Math.max(0, age) / outer
  return (place + between) / rings.length
}

const GOLDEN = 0.618_034
const SECTOR = (2 * Math.PI) / SKY.length
/** Keeps stars off the lines between the parts of the sky. */
const MARGIN = 0.1
/** Free space around a star. */
const GAP = 2.5
/**
 * Where there is no room, a star moves outwards in steps of this size, trying a few directions each time. From
 * the outermost ring it can only go back inwards.
 */
const STEP = 5
const STEPS = 12
const DIRECTIONS = 6
/** With more stars than this they become smaller, down to a size that can still be seen. */
const ROOMY = 130
const SMALLEST = 0.4
/** Stars that could touch each other stand in the same square of this size, or in one beside it. */
const SQUARE = 2 * SIZE.high + GAP

export interface Star {
  memory: Memory
  x: number
  y: number
  size: number
}

/** Finds out quickly whether a place is free, however many stars there are. */
class Squares {
  private readonly stars = new Map<string, Star[]>()

  private static number = (at: number) => Math.floor(at / SQUARE)

  add(star: Star) {
    const name = `${Squares.number(star.x)} ${Squares.number(star.y)}`
    const there = this.stars.get(name)
    if (there) there.push(star)
    else this.stars.set(name, [star])
  }

  isFree({ x, y, size }: Star, gap: number): boolean {
    const [column, row] = [Squares.number(x), Squares.number(y)]
    for (let i = column - 1; i <= column + 1; i++) {
      for (let j = row - 1; j <= row + 1; j++) {
        for (const star of this.stars.get(`${i} ${j}`) ?? []) {
          if (Math.hypot(star.x - x, star.y - y) <= size + star.size + gap) return false
        }
      }
    }
    return true
  }
}

/**
 * Where every memory stands. Neighbours in time are far apart in angle, and a star that would cover an older
 * one gives way. Older ones are placed first, so a new memory never moves the others.
 */
export function place(memories: readonly Memory[], now: number, inner: number, outer: number): Star[] {
  const rings = ringsFor(oldestOf(memories, now))
  const scale = Math.max(SMALLEST, Math.min(1, Math.sqrt(ROOMY / memories.length)))
  const counted = new Map<Category, number>()
  const stars: Star[] = []
  const squares = new Squares()
  for (const memory of [...memories].sort((a, b) => a.created_at - b.created_at)) {
    const nth = counted.get(memory.category) ?? 0
    counted.set(memory.category, nth + 1)
    const radius = inner + (outer - inner) * distance(now - memory.created_at, rings)
    const size = SIZE[memory.importance] * scale
    const at = (attempt: number): Star => {
      const across = MARGIN + ((0.5 + (nth + (attempt % DIRECTIONS)) * GOLDEN) % 1) * (1 - 2 * MARGIN)
      const angle = (SKY.indexOf(memory.category) + across) * SECTOR - Math.PI / 2
      const beyond = radius + STEP * Math.floor(attempt / DIRECTIONS)
      const far = beyond > outer ? Math.max(inner, radius - (beyond - outer)) : beyond
      return { memory, x: Math.cos(angle) * far, y: Math.sin(angle) * far, size }
    }
    let star = at(0)
    for (let i = 1; i < STEPS * DIRECTIONS && !squares.isFree(star, GAP * scale); i++) star = at(i)
    squares.add(star)
    stars.push(star)
  }
  return stars
}

export const oldestOf = (memories: readonly Memory[], now: number) =>
  memories.reduce((oldest, memory) => Math.max(oldest, now - memory.created_at), 0)
