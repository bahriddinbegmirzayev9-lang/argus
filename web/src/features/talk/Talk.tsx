import { motion } from 'motion/react'
import { useEffect, useRef } from 'react'
import { Link, useMatch, useNavigate } from 'react-router'
import { useMediaQuery } from '../../app/hooks'
import { seen } from '../../chat/activity'
import { NEW } from '../../chat/drafts'
import { open, useTalk } from '../../chat/talk'
import { CoreSpace } from '../../core3d/CoreSpace'
import { Icon } from '../../design/Icon'
import { useT } from '../../i18n'
import { selectShown, useAssistant } from '../../state/assistant'
import { ConversationMenu } from '../conversations/ConversationMenu'
import { Composer } from './Composer'
import { Presence } from './Presence'
import { Recent, StartStatus } from './Start'
import css from './Talk.module.css'
import { Thread } from './Thread'
import type { ThreadScroll } from './threadScroll'

function Head() {
  const t = useT()
  const navigate = useNavigate()
  const conversation = useTalk((s) => s.conversation)
  return (
    <header className={css.head}>
      <h1 key={conversation?.title} tabIndex={-1} title={conversation?.title}>
        {conversation?.title ?? t.nav.conversations}
      </h1>
      {conversation && <ConversationMenu conversation={conversation} onRemoved={() => void navigate('/')} />}
    </header>
  )
}

/** The start page and every conversation. One component, so that the field and the core stay and move. */
export function Talk() {
  const t = useT()
  const wanted = useMatch('/c/:id')?.params.id ?? null
  const place = useTalk((s) => s.id) ?? wanted
  const loaded = useTalk((s) => s.conversation?.id)
  const wide = useMediaQuery('(min-width: 1280px)')
  const phone = useMediaQuery('(max-width: 760px)')
  const shown = useAssistant(selectShown)
  const scroll = useRef<ThreadScroll | null>(null)

  useEffect(() => {
    void open(wanted)
  }, [wanted])
  // Leaving the page is leaving the conversation. Its answer goes on.
  useEffect(() => () => void open(null), [])
  useEffect(() => {
    if (loaded) seen(loaded)
  }, [loaded])

  return (
    <div className={css.talk} data-mode={!place ? 'start' : wide ? 'beside' : 'small'}>
      {place && phone && (
        <Link to="/conversations" className={css.back} aria-label={t.shell.back} title={t.shell.back}>
          <Icon name="chevron" />
        </Link>
      )}
      <div className={css.core} onWheel={(e) => scroll.current?.move(e.deltaMode ? e.deltaY * 24 : e.deltaY)}>
        <CoreSpace label={t.home.coreLabel(t.states[shown])} className={css.space} />
        {place && wide && <Presence />}
      </div>
      {place ? (
        <>
          <Head />
          <Thread scrollRef={scroll} />
        </>
      ) : (
        <StartStatus />
      )}
      <motion.div
        layout="position"
        // The field moves only between the start page and a conversation, not when it grows.
        layoutDependency={place !== null}
        transition={{ type: 'spring', stiffness: 210, damping: 30 }}
        className={css.composer}
      >
        <Composer place={place ?? NEW} onPage={(direction) => scroll.current?.page(direction)} />
      </motion.div>
      {!place && <Recent />}
    </div>
  )
}
