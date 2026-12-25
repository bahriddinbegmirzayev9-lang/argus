import { useMemo, useRef } from 'react'
import type { Note, Passage, Source, Work } from '../../api/client'
import { useT, type Dictionary } from '../../i18n'
import { clock } from '../../i18n/formats'
import { Coverage } from './Coverage'
import { placeOf } from './places'
import css from './Scale.module.css'

const PAGE_STEPS = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000]
const TIME_STEPS = [5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 18_000].map((seconds) => seconds * 1000)
const MOST_TICKS = 9
/** Marks closer than this could not be told apart. */
const NEAR = 0.008

interface Tick {
  at: number
  name: string
}

/** Round numbers of pages, or round times. Text without either has no measure that a reader would know. */
function ticksOf({ pages, duration_ms }: Source): Tick[] {
  const whole = duration_ms ?? pages
  if (!whole) return []
  const step = (duration_ms ? TIME_STEPS : PAGE_STEPS).find((one) => whole / one <= MOST_TICKS) ?? whole
  const ticks: Tick[] = []
  for (let at = step; at <= whole; at += step) {
    // Page 10 begins after nine others.
    ticks.push(duration_ms ? { at: at / whole, name: clock(at) } : { at: (at - 1) / whole, name: String(at) })
  }
  return ticks
}

interface Mark {
  at: number
  waiting: boolean
}

function marksOf(notes: readonly Note[], places: ReadonlyMap<number, number>): Mark[] {
  const marks: Mark[] = []
  const all = notes
    .flatMap(({ passage_id, status }) => {
      const at = passage_id === null ? undefined : places.get(passage_id)
      return at === undefined || status === 'paused' ? [] : [{ at, waiting: status === 'draft' }]
    })
    .sort((a, b) => a.at - b.at)
  for (const mark of all) {
    const last = marks.at(-1)
    if (last && mark.at - last.at < NEAR) last.waiting ||= mark.waiting
    else marks.push(mark)
  }
  return marks
}

/** Where the hand of the scale stands, and how it is moved. */
export interface Hand {
  /** From 0 to 1. */
  share: number
  /** What a reader would call this place. */
  name: string
  goTo: (share: number) => void
  /** One step, or a long one. */
  step: (by: 1 | -1, far: boolean) => void
}

/** Moves from passage to passage. */
function handOfText(
  t: Dictionary,
  passages: readonly Passage[],
  places: ReadonlyMap<number, number>,
  /** The passage that is being read. */
  at: number | null,
  onGo: (passage: number) => void,
): Hand {
  const index = Math.max(0, passages.findIndex((passage) => passage.id === at))
  const here = passages[index]
  const go = (i: number) => {
    const passage = passages[Math.min(passages.length - 1, Math.max(0, i))]
    if (passage && passage.id !== at) onGo(passage.id)
  }
  return {
    share: places.get(here?.id ?? -1) ?? 0,
    name: here ? placeOf(t, here) : '',
    // The last passage that begins before this point.
    goTo: (share) => go(passages.findLastIndex((passage) => (places.get(passage.id) ?? 0) <= share)),
    step: (by, far) => go(index + by * (far ? Math.max(1, Math.round(passages.length / 10)) : 1)),
  }
}

const STEP_MS = 5000

/** Moves through the time of a recording. */
export function handOfTime(ms: number, whole: number, onGo: (ms: number) => void): Hand {
  const go = (wanted: number) => onGo(Math.round(Math.min(whole, Math.max(0, wanted))))
  return {
    share: Math.min(1, ms / whole),
    name: clock(ms),
    goTo: (share) => go(share * whole),
    step: (by, far) => go(ms + by * (far ? whole / 10 : STEP_MS)),
  }
}

/**
 * The whole source on one line: what was read and studied, where Argus learned something, and what it does not
 * know. Moving along it moves the text, or the recording.
 */
export function Scale({
  source,
  work,
  places,
  notes,
  hand,
}: {
  source: Source
  work: Work | null
  /** Where each passage begins, from 0 to 1. */
  places: ReadonlyMap<number, number>
  notes: readonly Note[]
  hand: Hand
}) {
  const t = useT()
  const bar = useRef<HTMLDivElement>(null)
  const ticks = useMemo(() => ticksOf(source), [source])
  const marks = useMemo(() => marksOf(notes, places), [notes, places])
  const point = (x: number) => {
    const box = bar.current?.getBoundingClientRect()
    if (box?.width) hand.goTo(Math.min(1, Math.max(0, (x - box.left) / box.width)))
  }
  const onKeyDown = (e: React.KeyboardEvent) => {
    const moves: Partial<Record<string, () => void>> = {
      ArrowRight: () => hand.step(1, false),
      ArrowUp: () => hand.step(1, false),
      ArrowLeft: () => hand.step(-1, false),
      ArrowDown: () => hand.step(-1, false),
      PageUp: () => hand.step(1, true),
      PageDown: () => hand.step(-1, true),
      Home: () => hand.goTo(0),
      End: () => hand.goTo(1),
    }
    const move = moves[e.key]
    if (!move) return
    e.preventDefault()
    move()
  }
  const percent = Math.round(hand.share * 100)
  return (
    <div className={css.scale}>
      <div className={css.marks} aria-hidden="true">
        {marks.map((mark) => (
          <i key={mark.at} data-waiting={mark.waiting || undefined} style={{ left: `${mark.at * 100}%` }} />
        ))}
      </div>
      <div
        ref={bar}
        className={css.bar}
        role="slider"
        tabIndex={0}
        aria-label={t.learning.position}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={[hand.name, `${percent}%`].filter(Boolean).join(', ')}
        onKeyDown={onKeyDown}
        onPointerDown={(e) => {
          if (e.button !== 0) return
          e.currentTarget.setPointerCapture(e.pointerId)
          point(e.clientX)
        }}
        onPointerMove={(e) => {
          if (e.currentTarget.hasPointerCapture(e.pointerId)) point(e.clientX)
        }}
      >
        <Coverage source={source} work={work} />
        <span className={css.hand} style={{ left: `${hand.share * 100}%` }} />
      </div>
      {ticks.length > 0 && (
        <div className={`${css.ticks} reading`} aria-hidden="true">
          {ticks.map(({ at, name }) => (
            <span key={name} style={{ left: `${at * 100}%` }}>
              {name}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

/** The scale of a text. */
export function TextScale({
  passages,
  at,
  onGo,
  ...rest
}: Omit<Parameters<typeof Scale>[0], 'hand'> & {
  passages: readonly Passage[]
  at: number | null
  onGo: (passage: number) => void
}) {
  const t = useT()
  return <Scale {...rest} hand={handOfText(t, passages, rest.places, at, onGo)} />
}
