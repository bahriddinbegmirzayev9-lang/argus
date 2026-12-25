import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import type { GivenNote, GivenPage, GivenPassage, Recalled } from '../../api/client'
import { keepInView, placeBeside } from '../../design/controls'
import controls from '../../design/controls.module.css'
import { useT, type Dictionary } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import type { Cite } from '../../markdown/Markdown'
import { givenPath, placeOf } from '../learning/places'
import { Prose } from '../learning/Prose'
import css from './Recall.module.css'

/** What stands behind a number: a passage, and what was learned from it, of which one is enough. Or a page from the internet. */
export interface Cited {
  passage: GivenPassage | null
  notes: GivenNote[]
  page: GivenPage | null
}

/** Everything that answers here were given from the library, by its number. */
export type Sources = ReadonlyMap<number, Cited>

export function gather(all: readonly Recalled[]): Sources {
  const found = new Map<number, Cited>()
  const at = (number: number) => {
    if (!found.has(number)) found.set(number, { passage: null, notes: [], page: null })
    return found.get(number)!
  }
  for (const { passages, notes, pages } of all) {
    for (const page of pages) at(page.number).page = page
    for (const passage of passages) at(passage.number).passage = passage
    for (const note of notes) at(note.number).notes.push(note)
  }
  return found
}

const nameOf = (t: Dictionary, { source }: GivenPassage | GivenNote) => source ?? t.recall.ownWords

/** The part of an address that says whose page it is. */
export function siteOf(address: string): string {
  try {
    return new URL(address).hostname.replace(/^www\./, '')
  } catch {
    return address
  }
}

/** What a number stands for, or null if it is only a number. */
function labelOf(t: Dictionary, sources: Sources, number: number): string | null {
  const known = sources.get(number)
  if (known?.page) return t.recall.source(number, known.page.title || siteOf(known.page.address))
  const first = known?.passage ?? known?.notes[0]
  return first ? t.recall.source(number, nameOf(t, first)) : null
}

function Shown({ cited: { passage, notes, page } }: { cited: Cited }) {
  const t = useT()
  const f = useFormats()
  if (page) {
    return (
      <>
        <a href={page.address} target="_blank" rel="noopener noreferrer">
          {page.title || siteOf(page.address)}
        </a>
        <small>
          {siteOf(page.address)}, {f.moment(page.at)}
        </small>
        <div>
          <Prose text={page.text} />
        </div>
      </>
    )
  }
  const first = passage ?? notes[0]
  if (!first) return null
  const words = passage?.text ?? notes.find((note) => note.quote)?.quote ?? ''
  return (
    <>
      <Link to={givenPath(first)} title={t.recall.openSource}>
        {nameOf(t, first)}
      </Link>
      <small>{placeOf(t, first, words)}</small>
      {notes.map((note) => (
        <strong key={note.id}>{note.text}</strong>
      ))}
      {words && (
        <div>
          <Prose text={words} />
        </div>
      )}
    </>
  )
}

/** Makes the numbers in an answer open their source, and gives the one panel that shows it. */
export function useCitations(sources: Sources): [Cite | undefined, ReactNode] {
  const t = useT()
  const id = useId()
  const panel = useRef<HTMLDivElement>(null)
  /** The number whose source is open now. */
  const shown = useRef<number | null>(null)
  const [number, setNumber] = useState<number | null>(null)
  const cited = number === null ? undefined : sources.get(number)

  const cite = useMemo<Cite | undefined>(
    () =>
      sources.size === 0
        ? undefined
        : {
            panel: id,
            label: (n) => labelOf(t, sources, n),
            show: (n, button) => {
              if (!panel.current) return
              if (shown.current === n) {
                panel.current.hidePopover()
                return
              }
              setNumber(n)
              placeBeside(panel.current, button)
              if (shown.current === null) panel.current.showPopover()
              shown.current = n
            },
          },
    [id, sources, t],
  )
  // Another source may need more room than the one before it.
  useEffect(() => {
    if (panel.current && shown.current !== null) keepInView(panel.current)
  }, [number])

  return [
    cite,
    sources.size > 0 && (
      <div
        ref={panel}
        id={id}
        popover="auto"
        role="group"
        aria-label={number === null ? undefined : (labelOf(t, sources, number) ?? undefined)}
        className={`${controls.popover} ${css.source} glass`}
        onToggle={(e) => {
          if (e.newState === 'open') {
            keepInView(e.currentTarget)
            return
          }
          shown.current = null
          setNumber(null)
        }}
      >
        {cited && <Shown cited={cited} />}
      </div>
    ),
  ]
}
