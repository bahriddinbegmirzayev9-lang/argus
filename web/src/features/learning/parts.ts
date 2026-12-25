import type { Gap, Passage, Source } from '../../api/client'

/** From and to, as shares of a whole source. */
export type Part = readonly [from: number, to: number]

/** A smaller gap could not be seen. */
const LEAST = 0.006

const ON_PURPOSE: readonly Gap['why'][] = ['binary', 'generated', 'foreign']

/** Whether something is missing. What was written by a program or by others is left out on purpose. */
export const isLoss = (gap: Gap) => !ON_PURPOSE.includes(gap.why)

/** Whether it is about what a video shows, and not about what is said in it. */
export const isFilm = (gap: Gap) => gap.what === 'time' && gap.why === 'not_seen'

/** How much was read of a text that was too long. */
export const keptShare = ({ kept_chars, text_chars }: Source) => (text_chars > kept_chars ? kept_chars / text_chars : 1)

/** Where Argus does not know a source, in order and without overlaps. Gaps without a place are not among them. */
export function lostParts(source: Source): Part[] {
  const whole = source.pages ?? source.duration_ms
  const lost: Part[] = []
  let missing = 0
  for (const gap of source.gaps) {
    // Of a video that nobody has looked at, the words are known.
    if (isFilm(gap) && source.passages > 0) continue
    if (whole && (gap.what === 'page' || gap.what === 'time')) {
      const first = gap.what === 'page' ? 1 : 0
      lost.push(...gap.ranges.map(([from, to]): Part => [(from - first) / whole, to / whole]))
    }
    if (gap.what === 'file' && isLoss(gap)) missing += gap.count
  }
  const files = source.files ?? 1
  const end = Math.min(keptShare(source), files / (files + missing))
  if (end < 1) lost.push([end, 1])

  const joined: [number, number][] = []
  for (const [a, b] of lost.toSorted((one, other) => one[0] - other[0])) {
    const wider = Math.max(0, LEAST - (b - a)) / 2
    const [from, to] = [Math.max(0, a - wider), Math.min(1, b + wider)]
    const last = joined.at(-1)
    if (last && from <= last[1]) last[1] = Math.max(last[1], to)
    else joined.push([from, to])
  }
  return joined
}

const percent = (share: number) => `${(share * 100).toFixed(2)}%`

/** The strip as a background: bright where it was studied, dim where it was only read, nothing where it is unknown. */
export function paint(source: Source): string | undefined {
  if (source.read_at === null) return undefined
  const studied = source.passages > 0 ? source.studied / source.passages : 0
  const stops: string[] = []
  let at = 0
  for (const [from, to] of [...lostParts(source), [1, 1] as const]) {
    const middle = Math.min(Math.max(studied, at), from)
    if (middle > at) stops.push(`var(--studied) ${percent(at)} ${percent(middle)}`)
    if (from > middle) stops.push(`var(--read) ${percent(middle)} ${percent(from)}`)
    if (to > from) stops.push(`transparent ${percent(from)} ${percent(to)}`)
    at = to
  }
  return `linear-gradient(90deg, ${stops.join(', ')})`
}

/** Where each passage begins, as a share of the source. The gaps are measured in the same way. */
export function placesOf(source: Source, passages: readonly Passage[]): ReadonlyMap<number, number> {
  const places = new Map<number, number>()
  const { pages, duration_ms } = source
  const length = Math.max(1, source.text_chars)
  let before = 0
  passages.forEach((passage, i) => {
    if (duration_ms && passage.start_ms !== null) places.set(passage.id, passage.start_ms / duration_ms)
    else if (pages && passage.page !== null) {
      const { page } = passage
      let first = i
      while (passages[first - 1]?.page === page) first--
      let last = i
      while (passages[last + 1]?.page === page) last++
      places.set(passage.id, (page - 1 + (i - first) / (last - first + 1)) / pages)
    } else places.set(passage.id, Math.min(1, before / length))
    before += passage.text.length
  })
  return places
}
