import { memo, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type Ref } from 'react'
import { api, type Passage, type Picture, type Source, type SourceText } from '../../api/client'
import { useReducedMotion } from '../../app/hooks'
import { Dialog, IconButton } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { clock } from '../../i18n/formats'
import { placeOnWeb } from './places'
import { cut, Prose } from './Prose'
import { findWords } from './quote'
import css from './Source.module.css'

/** Files that are written in sentences. */
const PROSE = /(?:\.(?:txt|text|md|markdown|mdx|rst|adoc|pdf|epub|docx|odt|pptx|odp)|(?:^|\/)(?:license|copying|notice|authors|readme))$/i

/** Code and data, where columns matter. */
const isCode = ({ kind, name }: Source, path: string | null) =>
  kind === 'repository' ? path !== null && !PROSE.test(path) : kind === 'document' && /\.\w{1,10}$/.test(name) && !PROSE.test(name)

interface Part {
  passages: [Passage, ...Passage[]]
  /** Shown above it where a new one begins. */
  page: number | null
  path: string | null
}

/** Passages follow each other without a gap. One that was cut within a line goes on in the same paragraph. */
function partsOf(passages: readonly Passage[]): Part[] {
  const parts: Part[] = []
  for (const [i, passage] of passages.entries()) {
    const before = passages[i - 1]
    const samePage = before?.page === passage.page && before.path === passage.path
    if (samePage && before.origin === passage.origin && passage.start_ms === null && !before.text.endsWith('\n')) {
      parts.at(-1)!.passages.push(passage)
    } else {
      parts.push({
        passages: [passage],
        page: before?.page === passage.page ? null : passage.page,
        path: before?.path === passage.path ? null : passage.path,
      })
    }
  }
  return parts
}

/** Each picture stands at the passage that describes it, or else at the end of its page. */
function picturesOf({ passages, pictures }: SourceText): ReadonlyMap<number | null, Picture[]> {
  const found = new Map<number | null, Picture[]>()
  for (const picture of pictures) {
    const near = passages.findLast((passage) => picture.page !== null && passage.page === picture.page)
    const at = picture.passage_id ?? near?.id ?? null
    found.set(at, [...(found.get(at) ?? []), picture])
  }
  return found
}

function Words({
  passage: { id, text, times },
  code,
  wanted,
  quote,
  said,
}: {
  passage: Passage
  /** Where "#" begins a remark. */
  code: boolean
  wanted: boolean
  quote: string | null
  /** When the stretch begins that is being said. */
  said: number | null
}) {
  const at = wanted && quote ? findWords(text, quote) : null
  return (
    <span data-passage={id} data-wanted={(wanted && !at) || undefined}>
      {times.length > 0 ? (
        times.map(([from, ms], i) => (
          <span key={from} data-at={ms} data-said={ms === said || undefined}>
            {cut(text, [from, times[i + 1]?.[0] ?? text.length], at)}
          </span>
        ))
      ) : code ? (
        cut(text, [0, text.length], at)
      ) : (
        <Prose text={text} mark={at} />
      )}
    </span>
  )
}

interface Shown {
  name: string
  src: string
}

const Pictures = ({ of: { id }, all, onShow }: { of: Source; all: readonly Picture[]; onShow: (shown: Shown) => void }) => {
  const t = useT()
  return all.map((picture) => {
    const src = api.pictureUrl(id, picture.id)
    return (
      <button key={picture.id} type="button" className={css.picture} onClick={() => onShow({ name: t.learning.picture, src })}>
        <img src={src} alt={t.learning.picture} width={picture.width} height={picture.height} loading="lazy" />
      </button>
    )
  })
}

/** A piece of the text. It is only drawn again when something in it changes, because a book has thousands of them. */
const Piece = memo(function Piece({
  source,
  part: { passages, page, path },
  pictures,
  wanted,
  quote,
  said,
  onShow,
  onHear,
}: {
  source: Source
  part: Part
  pictures: ReadonlyMap<number | null, Picture[]>
  /** The passage to be marked, if it is one of these. */
  wanted: number | null
  quote: string | null
  /** When the stretch begins that is being said, if it is in one of these. */
  said: number | null
  onShow: (shown: Shown) => void
  /** Plays it from a moment. Without it there is no sound. */
  onHear: ((ms: number) => void) | null
}) {
  const t = useT()
  const [first] = passages
  const code = isCode(source, first.path)
  const { start_ms } = first
  const onWeb = path !== null || start_ms !== null ? placeOnWeb(source, first) : null
  return (
    <div className={css.piece} data-origin={first.origin} data-code={code || undefined}>
      {path !== null && (
        <small className={css.file}>
          {onWeb ? (
            <a href={onWeb} target="_blank" rel="noreferrer" title={t.learning.onWeb}>
              {path}
            </a>
          ) : (
            path
          )}
        </small>
      )}
      {page !== null && (
        <small className={css.page}>
          {t.learning.page(page)}
          {source.media_type === 'application/pdf' && source.original && (
            <IconButton
              icon="image"
              label={t.learning.showPage(page)}
              onClick={() => onShow({ name: t.learning.page(page), src: api.pageUrl(source.id, page) })}
            />
          )}
        </small>
      )}
      {start_ms !== null && (
        <small className={`${css.moment} reading`}>
          {onHear ? (
            <button type="button" title={t.learning.player.from(clock(start_ms))} onClick={() => onHear(start_ms)}>
              {clock(start_ms)}
            </button>
          ) : onWeb ? (
            <a href={onWeb} target="_blank" rel="noreferrer" title={t.learning.player.onWeb(clock(start_ms))}>
              {clock(start_ms)}
            </a>
          ) : (
            clock(start_ms)
          )}
        </small>
      )}
      {passages.map(({ id }) => pictures.has(id) && <Pictures key={id} of={source} all={pictures.get(id)!} onShow={onShow} />)}
      {first.origin === 'seen' && (
        <small className={css.remark}>
          <Icon name="image" size={16} />
          {t.learning.seen}
        </small>
      )}
      <div className={css.words}>
        {passages.map((passage) => (
          <Words key={passage.id} passage={passage} code={code} wanted={passage.id === wanted} quote={quote} said={said} />
        ))}
      </div>
    </div>
  )
})

export interface ReaderHandle {
  /** Brings a passage to the top of the view. */
  go: (passage: number) => void
  /** Brings what is said at a moment into view, by the moment at which its stretch begins. */
  hear: (said: number) => void
  /** Brings what is marked into view. */
  find: () => void
}

/** The place where the eye reads, below the upper edge of the text. */
const LINE = 40
/** Heights of parts that were never drawn are only estimated, so a jump has to be corrected. */
const CORRECTIONS = 6
/** After a jump the hand stays where the user put it, even if the text ends before that. */
const QUIET_MS = 400
const SMOOTH_MS = 900
/** What is being said may be anywhere in this part of the view before the text moves on. */
const [HIGHEST, LOWEST] = [0.04, 0.6]

/** What scrolls the text, and the part of the screen in which it is seen. */
function viewOf(body: HTMLElement) {
  const scrolls = body.scrollHeight > body.clientHeight
  const { top, height } = scrolls ? body.getBoundingClientRect() : { top: 0, height: window.innerHeight }
  return { mover: scrolls ? body : body.closest('[data-scroller]'), top, height }
}

/** The text of a source as models get it, opened at one passage if there is one to look for. */
export const Reader = memo(function Reader({
  text,
  wanted,
  quote,
  said,
  playing,
  handle,
  onPlace,
  onHear,
}: {
  text: SourceText
  wanted: number | null
  /** The words within that passage. */
  quote: string | null
  /** When the stretch begins that is being said. */
  said: number | null
  /** Whether the text moves on with it. */
  playing: boolean
  handle: Ref<ReaderHandle>
  /** Told which passage is being read. */
  onPlace: (passage: number) => void
  /** Plays it from a moment. Without it there is no sound. */
  onHear: ((ms: number) => void) | null
}) {
  const t = useT()
  const { source, passages } = text
  const body = useRef<HTMLDivElement>(null)
  const quietUntil = useRef(0)
  const still = useReducedMotion()
  const [shown, setShown] = useState<Shown | null>(null)
  const [lost, setLost] = useState(false)
  const parts = useMemo(() => partsOf(passages), [passages])
  const pictures = useMemo(() => picturesOf(text), [text])
  const loose = pictures.get(null)

  /** `room` is how much of the text stays in view above it, as a share. */
  const bring = useCallback((selector: string, room: number) => {
    const view = body.current
    quietUntil.current = performance.now() + QUIET_MS
    let left = CORRECTIONS
    const step = () => {
      const target = view?.querySelector(selector)
      // It may be hidden, on a screen without room for both sides.
      if (!view || !target || target.getClientRects().length === 0) return
      const box = target.getBoundingClientRect()
      const { mover, top, height } = viewOf(view)
      const off = box.top - top - Math.max(LINE, (height - box.height) * room)
      if (Math.abs(off) < 2) return
      mover?.scrollBy({ top: off, behavior: 'instant' })
      if (--left > 0) requestAnimationFrame(step)
    }
    step()
  }, [])

  const find = useCallback(() => bring('[data-wanted]', 0.38), [bring])
  useImperativeHandle(
    handle,
    () => ({
      find,
      go: (passage) => bring(`[data-passage="${passage}"]`, 0),
      hear: (at) => bring(`[data-at="${at}"]`, 0.3),
    }),
    [bring, find],
  )
  useEffect(() => {
    if (wanted !== null) find()
  }, [wanted, quote, passages, find])

  const last = useRef<{ element: Element | null; playing: boolean }>({ element: null, playing: false })
  useEffect(() => {
    const view = body.current
    const element = said === null ? null : (view?.querySelector(`[data-at="${said}"]`) ?? null)
    const before = last.current
    last.current = { element, playing }
    if (!playing || !view || !element) return
    const { mover, top, height } = viewOf(view)
    // Whoever has scrolled away from what is being said wants to read there.
    if (before.playing && before.element) {
      const box = before.element.getBoundingClientRect()
      if (box.bottom < top || box.top > top + height) return
    }
    const box = element.getBoundingClientRect()
    if (box.height === 0 || (box.top >= top + height * HIGHEST && box.bottom <= top + height * LOWEST)) return
    quietUntil.current = performance.now() + SMOOTH_MS
    mover?.scrollBy({ top: box.top - top - height * 0.25, behavior: still ? 'instant' : 'smooth' })
  }, [said, playing, still])

  useEffect(() => {
    let frame = 0
    const look = () => {
      frame = 0
      const view = body.current
      if (!view || performance.now() < quietUntil.current) return
      const area = view.getBoundingClientRect()
      const element = document.elementFromPoint(area.left + area.width / 2, Math.max(area.top, 0) + LINE + 12)
      const part = element?.closest(`.${css.piece}`)
      const found = element?.closest('[data-passage]') ?? part?.querySelector('[data-passage]')
      const id = Number(found?.getAttribute('data-passage'))
      if (id) onPlace(id)
    }
    const onScroll = () => {
      frame ||= requestAnimationFrame(look)
    }
    window.addEventListener('scroll', onScroll, { capture: true, passive: true })
    return () => {
      window.removeEventListener('scroll', onScroll, { capture: true })
      cancelAnimationFrame(frame)
    }
  }, [onPlace])

  const show = useCallback((picture: Shown) => {
    setLost(false)
    setShown(picture)
  }, [])
  return (
    <>
      <div
        ref={body}
        className={css.text}
        data-heard={onHear !== null || undefined}
        tabIndex={0}
        role="group"
        aria-label={t.learning.says}
        onClick={(e) => {
          const at = (e.target as Element).closest('[data-at]')?.getAttribute('data-at')
          // Marking words to copy them ends with a click too.
          if (at && getSelection()?.isCollapsed !== false) onHear?.(Number(at))
        }}
      >
        {passages[0]?.origin === 'heard' && <p className={css.remark}>{t.learning.heard}</p>}
        {loose && <Pictures of={source} all={loose} onShow={show} />}
        {parts.map((part) => {
          const has = wanted !== null && part.passages.some((passage) => passage.id === wanted)
          const speaks = said !== null && part.passages.some(({ times }) => times.some(([, ms]) => ms === said))
          return (
            <Piece
              key={part.passages[0].id}
              source={source}
              part={part}
              pictures={pictures}
              wanted={has ? wanted : null}
              quote={has ? quote : null}
              said={speaks ? said : null}
              onShow={show}
              onHear={onHear}
            />
          )
        })}
      </div>
      <Dialog open={shown !== null} onClose={() => setShown(null)} title={shown?.name ?? ''} wide>
        {shown && (
          <div className={css.shown}>
            {lost ? <p role="alert">{errorText(t, 'internal')}</p> : <img src={shown.src} alt={shown.name} onError={() => setLost(true)} />}
          </div>
        )}
      </Dialog>
    </>
  )
})
