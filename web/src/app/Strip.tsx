import { useEffect, useRef } from 'react'
import { Link, useNavigate } from 'react-router'
import { useActivity } from '../chat/activity'
import { useTalk } from '../chat/talk'
import { Button, IconButton, Key } from '../design/controls'
import { Icon } from '../design/Icon'
import { sourcePath, testPath } from '../features/learning/places'
import { stopHands } from '../hands/tracker'
import { useT } from '../i18n'
import { useAssistant, type AssistantState } from '../state/assistant'
import { useCreatorUntil } from '../state/creator'
import { useHands } from '../state/hands'
import { seenNews, useLearning, type News } from '../state/learning'
import { useServer } from '../state/server'
import { useVoice } from '../state/voice'
import { endVoice } from '../voice/talking'
import { stopEverything } from './control'
import { pathOf } from './destinations'
import { hasExtras } from './extras'
import { useMediaQuery, useNow } from './hooks'
import css from './Shell.module.css'
import { useUi } from './ui'

const newsPath = ({ id, what }: News) => (what === 'quiz' ? testPath(id) : what === 'failed' ? pathOf('learning') : sourcePath(id))

const WRITING: readonly AssistantState[] = ['processing', 'thinking', 'planning', 'executing', 'awaiting_permission', 'answering']

/** Creator Mode never stays on unnoticed. */
function CreatorSign({ until, short }: { until: number; short: boolean }) {
  const t = useT()
  const roomy = useMediaQuery('(min-width: 900px)') && !short
  const left = t.creator.left(Math.max(1, Math.ceil((until - useNow()) / 60_000)))
  return (
    <Link to={pathOf(hasExtras() ? 'creator' : 'security')} className={css.creator} aria-label={`${t.creator.on}, ${left}`} title={t.creator.on}>
      <Icon name={hasExtras() ? 'creator' : 'lock'} size={18} />
      {roomy && t.creator.on}
      <small aria-hidden="true">{left}</small>
    </Link>
  )
}

/** Neither does the camera. One press turns it off. */
function CameraSign({ short }: { short: boolean }) {
  const t = useT()
  const roomy = useMediaQuery('(min-width: 900px)') && !short
  return (
    <button type="button" className={css.creator} aria-label={`${t.hands.sign}. ${t.hands.off}`} title={t.hands.off} onClick={stopHands}>
      <Icon name="camera" size={18} />
      {roomy && t.hands.sign}
      <Icon name="close" size={14} />
    </button>
  )
}

/** Nor does the microphone. */
function MicrophoneSign({ short }: { short: boolean }) {
  const t = useT()
  const roomy = useMediaQuery('(min-width: 900px)') && !short
  const muted = useVoice((s) => s.muted)
  return (
    <button type="button" className={css.creator} aria-label={`${t.voice.sign}. ${t.voice.off}`} title={t.voice.off} onClick={endVoice}>
      <Icon name={muted ? 'micOff' : 'mic'} size={18} />
      {roomy && t.voice.sign}
      <Icon name="close" size={14} />
    </button>
  )
}

/** Tells the page how wide the strip is, because the title of a conversation ends before it. */
function useWidthForAll() {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const strip = ref.current
    if (!strip) return
    const observer = new ResizeObserver(() => strip.parentElement?.style.setProperty('--strip', `${strip.offsetWidth}px`))
    observer.observe(strip)
    return () => observer.disconnect()
  }, [])
  return ref
}

/** Always within reach: a new conversation, every command, and stop. */
export function Strip({ phone, conversing }: { phone: boolean; conversing: boolean }) {
  const t = useT()
  const navigate = useNavigate()
  const open = useUi((s) => s.open)
  const state = useAssistant((s) => s.state)
  const answering = useTalk((s) => s.live !== null)
  const roomy = useMediaQuery('(min-width: 1500px)')
  const wide = useMediaQuery('(min-width: 1180px)')
  const creatorUntil = useCreatorUntil()
  const watching = useHands((s) => s.phase !== 'off')
  const listening = useVoice((s) => s.mode !== 'off')
  const ref = useWidthForAll()
  // The answer on screen has its own stop button beside the message field, and the microphone has its sign.
  const stoppable =
    state !== 'idle' && state !== 'error' && !(listening && state === 'listening') && !(conversing && answering && WRITING.includes(state))
  return (
    <div ref={ref} className={css.strip}>
      {/* The title of a conversation is in the same line. */}
      {creatorUntil !== null && !(conversing && phone) && <CreatorSign until={creatorUntil} short={conversing} />}
      {watching && <CameraSign short={conversing} />}
      {listening && <MicrophoneSign short={conversing} />}
      {stoppable && (
        <Button icon="stop" active onClick={() => stopEverything()}>
          {t.shell.stop}
        </Button>
      )}
      {conversing &&
        (roomy ? (
          <Button icon="new" onClick={() => void navigate('/')}>
            {t.shell.newChat}
          </Button>
        ) : (
          <IconButton icon="new" quiet={false} label={t.shell.newChat} onClick={() => void navigate('/')} />
        ))}
      {!(conversing && phone) &&
        (wide ? (
          <Button icon="search" onClick={() => open('commands')} aria-keyshortcuts="Control+K">
            {t.shell.commands}
            <span className={css.keys} aria-hidden="true">
              <Key>Ctrl</Key>
              <Key>K</Key>
            </span>
          </Button>
        ) : (
          <IconButton icon="search" quiet={false} label={t.shell.commands} onClick={() => open('commands')} aria-keyshortcuts="Control+K" />
        ))}
    </div>
  )
}

/** News that is not about the page itself. */
export function Notices({ start }: { start: boolean }) {
  const t = useT()
  const online = useServer((s) => s.online)
  const ready = useActivity((s) => s.ready)
  const here = useTalk((s) => s.id)
  const runs = useActivity((s) => s.runs)
  // The question in the conversation on screen is there itself.
  const asking = runs.filter((run) => run.phase === 'asking' && run.conversation_id !== here)
  const news = useLearning((s) => s.news)
  const message = useUi((s) => s.message)
  return (
    <div className={css.notices} role="status">
      {/* The start page says this in its own words. */}
      {online === false && !start && <p>{t.errors.offline}</p>}
      {message && (
        <p>
          {message.text}
          {message.action && (
            <button
              type="button"
              onClick={() => {
                message.action?.run()
                useUi.setState({ message: null })
              }}
            >
              {message.action.label}
            </button>
          )}
        </p>
      )}
      {asking.map((run) => (
        <Link key={run.id} to={`/c/${run.conversation_id}`} data-asks>
          <i aria-hidden="true" />
          {t.approval.elsewhere(run.title)}
        </Link>
      ))}
      {ready.map((item) => (
        <Link key={item.id} to={`/c/${item.id}`}>
          <i aria-hidden="true" />
          {t.shell.answerReady(item.title)}
        </Link>
      ))}
      {news.map((item) => (
        <Link key={item.id} to={newsPath(item)} onClick={() => seenNews((other) => other.id === item.id)}>
          <i aria-hidden="true" />
          {t.learning.news[item.what](item.name)}
        </Link>
      ))}
    </div>
  )
}
