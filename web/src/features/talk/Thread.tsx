import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { useShallow } from 'zustand/react/shallow'
import type { Message } from '../../api/client'
import { useReducedMotion } from '../../app/hooks'
import { useActivity } from '../../chat/activity'
import { showVersion, useTalk } from '../../chat/talk'
import { IconButton } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { isToday, sameDay, useFormats } from '../../i18n/formats'
import { Answer } from './Answer'
import { gather, type Sources } from './Citations'
import { HoldContext } from './hold'
import { Question } from './Question'
import { Learned } from './Recall'
import css from './thread.module.css'
import { ThreadScroll } from './threadScroll'

interface Turn {
  /** The place of its first message in the conversation. */
  start: number
  messages: Message[]
}

/** A question and its answer belong together. */
function inTurns(messages: readonly Message[]): Turn[] {
  const turns: Turn[] = []
  messages.forEach((message, i) => {
    if (message.role === 'user' || turns.length === 0) turns.push({ start: i, messages: [message] })
    else turns.at(-1)!.messages.push(message)
  })
  return turns
}

/** Everything from the library that was given to an answer here. A later answer may refer to it too. */
function useSources(): Sources {
  const given = useTalk(useShallow((s) => s.conversation?.messages.flatMap((m) => m.recalled ?? []) ?? []))
  return useMemo(() => gather(given), [given])
}

/** Says once, for people who listen to the page, that an answer is ready. */
function Announcer() {
  const t = useT()
  const live = useTalk((s) => s.live?.id ?? null)
  const [said, setSaid] = useState('')
  const before = useRef(live)
  useEffect(() => {
    if (before.current && !live) {
      const ended = useTalk.getState().conversation?.messages.find((m) => m.id === before.current)
      setSaid(ended?.status === 'complete' ? t.chat.ready : ended?.status === 'stopped' ? t.chat.stopped : '')
    } else if (live) setSaid('')
    before.current = live
  }, [live, t])
  return (
    <p role="status" className="visually-hidden">
      {said}
    </p>
  )
}

/** The messages, along a line that has a mark for each of them. */
export function Thread({ scrollRef }: { scrollRef: RefObject<ThreadScroll | null> }) {
  const t = useT()
  const f = useFormats()
  const navigate = useNavigate()
  const [search] = useSearchParams()
  const wanted = search.get('m')
  const conversation = useTalk((s) => s.conversation)
  const failed = useTalk((s) => s.failed)
  const free = useTalk((s) => s.live === null)
  const calm = useReducedMotion()
  const view = useRef<HTMLDivElement>(null)
  const content = useRef<HTMLDivElement>(null)
  const [away, setAway] = useState(false)
  const steps = useTalk((s) => s.live?.steps.length ?? 0)
  const asks = useTalk((s) => s.live?.steps.some((step) => step.status === 'asking') ?? false)

  useLayoutEffect(() => {
    if (!view.current || !content.current) return
    const scroll = new ThreadScroll(view.current, content.current, setAway)
    scrollRef.current = scroll
    return () => {
      scrollRef.current = null
      scroll.dispose()
    }
  }, [scrollRef])
  useLayoutEffect(() => {
    if (scrollRef.current) scrollRef.current.calm = calm
  }, [scrollRef, calm])

  const messages = conversation?.messages
  const turns = useMemo(() => inTurns(messages ?? []), [messages])
  const sources = useSources()

  const shown = useRef<{ id: string; last: string | undefined } | null>(null)
  useLayoutEffect(() => {
    const scroll = scrollRef.current
    if (!scroll || !conversation) return
    const last = conversation.messages.at(-1)
    const before = shown.current
    shown.current = { id: conversation.id, last: last?.id }
    if (before?.id !== conversation.id) {
      scroll.open(useActivity.getState().ready.some((item) => item.id === conversation.id))
    } else if (before.last !== last?.id && last?.status === 'running') {
      scroll.showLast()
    } else {
      scroll.restore()
    }
  }, [scrollRef, conversation])

  useEffect(() => {
    if (steps > 0) scrollRef.current?.watch()
  }, [scrollRef, conversation, steps, asks])

  // A search result points at one message, which may be in a version that is not on screen.
  const looked = useRef<string | null>(null)
  useEffect(() => {
    if (!wanted || !conversation) return
    const element = content.current?.querySelector<HTMLElement>(`[data-message="${CSS.escape(wanted)}"]`)
    if (!element) {
      if (looked.current !== wanted) {
        looked.current = wanted
        void showVersion(wanted).catch(() => undefined)
      }
      return
    }
    scrollRef.current?.show(element)
    element.dataset.found = 'true'
    window.setTimeout(() => delete element.dataset.found, 2600)
    void navigate(`/c/${conversation.id}`, { replace: true })
  }, [scrollRef, conversation, navigate, wanted])

  const hold = useCallback((index: string) => scrollRef.current?.hold(index), [scrollRef])

  return (
    <div className={css.thread}>
      <div ref={view} className={css.view}>
        <HoldContext value={hold}>
          <div ref={content}>
            {turns.map((turn, i) => {
              const first = turn.messages[0]!
              const previous = messages?.[turn.start - 1]
              const learned = turn.messages.flatMap((message) => message.learned)
              const newDay = previous ? !sameDay(previous.created_at, first.created_at) : !isToday(first.created_at)
              return (
                // The place, not the message: another version of a question takes over its turn.
                <section key={turn.start} className={css.turn}>
                  {newDay && <p className={css.day}>{f.day(first.created_at, t)}</p>}
                  {turn.messages.map((message, k) => {
                    const index = String(turn.start + k)
                    return message.role === 'user' ? (
                      <Question key={message.id} message={message} index={index} free={free} />
                    ) : (
                      <Answer
                        key={message.id}
                        message={message}
                        index={index}
                        free={free}
                        last={i === turns.length - 1}
                        sources={sources}
                      />
                    )
                  })}
                  {learned.length > 0 && <Learned memories={learned} />}
                </section>
              )
            })}
          </div>
        </HoldContext>
        {!conversation && (
          <div className={css.empty} role="status">
            {failed ? (
              <>
                <p>{errorText(t, failed)}</p>
                <Link className={css.link} to="/conversations">
                  {t.nav.conversations}
                </Link>
              </>
            ) : (
              <p className={css.progress}>{t.chat.loading}</p>
            )}
          </div>
        )}
      </div>
      {away && (
        <IconButton
          icon="down"
          quiet={false}
          className={css.toEnd}
          data-asks={asks || undefined}
          label={asks ? `${t.states.awaiting_permission}. ${t.chat.toEnd}` : t.chat.toEnd}
          onClick={() => scrollRef.current?.toEnd()}
        />
      )}
      <Announcer />
    </div>
  )
}
