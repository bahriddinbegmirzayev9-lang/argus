import { memory } from '../../testing/fakeServer'
import { distance, place, ringsFor, SKY } from './stars'

const NOW = 1_800_000_000_000
const HOUR = 3_600_000
const DAY = 24 * HOUR
const INNER = 30
const OUTER = 158
const aged = (age: number, values: Parameters<typeof memory>[1] = {}) => memory(`${age}`, { created_at: NOW - age, ...values })
const far = ({ x, y }: { x: number; y: number }) => Math.hypot(x, y)

it('gives every kind of memory its own part of the sky', () => {
  const stars = place(SKY.flatMap((category) => [1, 2, 3].map((n) => aged(n * DAY, { category }))), NOW, INNER, OUTER)
  for (const { memory: { category }, x, y } of stars) {
    const clockwiseFromTop = (Math.atan2(x, -y) + 2 * Math.PI) % (2 * Math.PI)
    expect(Math.floor(clockwiseFromTop / (Math.PI / 3))).toBe(SKY.indexOf(category))
  }
})

it('shows the age of a memory by its distance from the centre', () => {
  const rings = ringsFor(20 * DAY)
  expect(rings.map(([name]) => name)).toEqual(['day', 'week', 'month'])
  const ages = [0, HOUR, 12 * HOUR, DAY, 3 * DAY, 7 * DAY, 20 * DAY, 30 * DAY]
  const distances = ages.map((age) => distance(age, rings))
  expect(distances).toEqual(distances.toSorted((a, b) => a - b))
  expect(distances[0]).toBe(0)
  expect(distance(DAY, rings)).toBeCloseTo(1 / 3)
  expect(distance(30 * DAY, rings)).toBeCloseTo(1)
  // Even the first memories, which are seconds old, have three rings around them, and nothing ever stands outside.
  expect(ringsFor(0).map(([name]) => name)).toEqual(['minute', 'ten', 'hour'])
  expect(ringsFor(90_000 * DAY).at(-1)![0]).toBe('decade')
  expect(distance(90_000 * DAY, ringsFor(90_000 * DAY))).toBe(1)
})

it.each([
  ['many came at once', 120, (i: number) => (i % 3 === 0 ? 5 * DAY : i * HOUR)],
  ['there are hundreds', 600, (i: number) => (1 + ((i * 37) % 300)) * DAY],
])('keeps the stars apart and inside the outermost ring when %s', (_, count, age) => {
  const importances = ['high', 'normal', 'low'] as const
  const many = Array.from({ length: count }, (_, i) =>
    aged(age(i), { category: SKY[i % SKY.length], importance: importances[i % 3] }),
  )
  const stars = place(many, NOW, INNER, OUTER)
  expect(stars).toHaveLength(count)
  expect(Math.max(...stars.map(far))).toBeLessThanOrEqual(OUTER + 0.001)
  const touching = stars.flatMap((a, i) =>
    stars.slice(i + 1).filter((b) => Math.hypot(a.x - b.x, a.y - b.y) <= a.size + b.size),
  )
  expect(touching).toHaveLength(0)
})

it('does not move the others when a new memory comes', () => {
  const before = Array.from({ length: 30 }, (_, i) => aged((i + 1) * 5 * HOUR, { category: SKY[i % 2] }))
  const places = (memories: typeof before) => new Map(place(memories, NOW, INNER, OUTER).map((star) => [star.memory.id, [star.x, star.y]]))
  const [old, now] = [places(before), places([aged(0), ...before])]
  for (const [id, where] of old) expect(now.get(id)).toEqual(where)
})
