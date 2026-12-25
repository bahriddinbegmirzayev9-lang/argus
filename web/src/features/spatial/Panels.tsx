import { memo, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { api, type Source, type Summary } from '../../api/client'
import { pathOf } from '../../app/destinations'
import { useNow } from '../../app/hooks'
import { PRODUCT } from '../../app/product'
import { seen } from '../../chat/activity'
import { NEW } from '../../chat/drafts'
import { open, useTalk } from '../../chat/talk'
import { CoreSpace } from '../../core3d/CoreSpace'
import { Choice, IconButton, Popover, TextBox, TextField } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { selectShown, useAssistant } from '../../state/assistant'
import { sources } from '../../state/learning'
import { alter, bodies, showsSame, type ItemOf, type SpaceItem } from '../../state/space'
import { Activity, LatestSteps } from '../command-center/Chat'
import { KIND_ICONS } from '../learning/facts'
import { sourcePath } from '../learning/places'
import { Reader, type ReaderHandle } from '../learning/Reader'
import { useSourceText } from '../learning/useSourceText'
import { Asked } from '../security/Asked'
import { Composer } from '../talk/Composer'
import { Presence } from '../talk/Presence'
import { Thread } from '../talk/Thread'
import type { ThreadScroll } from '../talk/threadScroll'
import { BodyPanel, BodyTools } from './BodyPanel'
import css from './Spatial.module.css'

const LONGEST_NOTE = 20_000

/** The assistant itself. */
function CorePanel() {
  const t = useT()
  const shown = useAssistant(selectShown)
  return (
    <>
      <CoreSpace label={t.home.coreLabel(t.states[shown])} className={css.core} />
      <Presence />
    </>
  )
}

function TalkPanel({ item }: { item: ItemOf<'talk'> }) {
  const t = useT()
  const wanted = item.conversation_id
  const place = useTalk((s) => s.id) ?? wanted
  const loaded = useTalk((s) => s.conversation?.id)
  const scroll = useRef<ThreadScroll | null>(null)
  useEffect(() => void open(wanted), [wanted])
  // Without it, nobody looks at the conversation any more. Its answer goes on.
  useEffect(() => () => void open(null), [])
  useEffect(() => {
    if (loaded) seen(loaded)
  }, [loaded])
  return (
    <div className={css.talk}>
      {place ? <Thread scrollRef={scroll} /> : <p>{t.space.talkEmpty}</p>}
      <Composer
        waits
        place={place ?? NEW}
        onPage={(direction) => scroll.current?.page(direction)}
        onBegun={(id) => alter<'talk'>(item, () => ({ conversation_id: id }))}
      />
    </div>
  )
}

/** The newest conversations. All of them are on their own page. */
function NewestConversations({ current, onChoose }: { current: string | null; onChoose: (id: string | null) => void }) {
  const t = useT()
  const f = useFormats()
  const [newest, setNewest] = useState<Summary[]>([])
  useEffect(() => {
    const leaving = new AbortController()
    api.conversations().then(
      ({ conversations }) => !leaving.signal.aborted && setNewest(conversations.slice(0, 10)),
      () => undefined,
    )
    return () => leaving.abort()
  }, [])
  return (
    <div className={css.menu}>
      <Choice icon="new" onClick={() => onChoose(null)}>
        {t.shell.newChat}
      </Choice>
      {newest.map(({ id, title, updated_at }) => (
        <Choice key={id} icon={id === current ? 'check' : 'conversations'} onClick={() => onChoose(id)}>
          <span>{title}</span>
          <small>{f.moment(updated_at)}</small>
        </Choice>
      ))}
    </div>
  )
}

function TalkTools({ item }: { item: ItemOf<'talk'> }) {
  const t = useT()
  const id = item.conversation_id
  return (
    <>
      <Popover label={t.space.talkChoose} button={(opens) => <IconButton icon="words" label={t.space.talkChoose} {...opens} />}>
        {(close) => (
          <NewestConversations
            current={id}
            onChoose={(chosen) => {
              alter<'talk'>(item, () => ({ conversation_id: chosen }))
              close()
            }}
          />
        )}
      </Popover>
      {id && <OwnPage to={`/c/${id}`} />}
    </>
  )
}

function OwnPage({ to }: { to: string }) {
  const t = useT()
  return (
    <Link to={to} className={css.tool} aria-label={t.space.ownPage} title={t.space.ownPage}>
      <Icon name="enlarge" size={18} />
    </Link>
  )
}

function NowPanel() {
  return (
    <div className={css.now}>
      <Asked />
      <Activity now={useNow()} />
      <LatestSteps />
    </div>
  )
}

function NotePanel({ item }: { item: ItemOf<'note'> }) {
  const t = useT()
  return (
    <TextBox
      className={css.note}
      aria-label={t.space.kinds.note}
      placeholder={t.space.noteHint}
      maxLength={LONGEST_NOTE}
      value={item.text}
      onChange={(e) => {
        const text = e.target.value
        alter<'note'>(item, () => ({ text }))
      }}
    />
  )
}

const nowhere = () => undefined

function Reading({ source }: { source: Source }) {
  const t = useT()
  const { value: text, failed } = useSourceText(source)
  const reader = useRef<ReaderHandle>(null)
  if (failed) return <p role="alert">{errorText(t, failed)}</p>
  return text && <Reader text={text} wanted={null} quote={null} said={null} playing={false} handle={reader} onPlace={nowhere} onHear={null} />
}

/** From this many on, looking for one takes longer than typing a part of its name. */
const MANY = 8

function ChooseSource({ all, onChoose }: { all: readonly Source[]; onChoose: (id: string) => void }) {
  const t = useT()
  const [text, setText] = useState('')
  const wanted = text.trim().toLowerCase()
  const found = useMemo(() => all.filter((source) => source.read_at !== null && source.name.toLowerCase().includes(wanted)), [all, wanted])
  return (
    <div className={css.choose}>
      {all.length > MANY && (
        <TextField type="search" aria-label={t.space.sourceSearch} placeholder={t.space.sourceSearch} value={text} onChange={(e) => setText(e.target.value)} />
      )}
      {found.map(({ id, kind, name }) => (
        <Choice key={id} icon={KIND_ICONS[kind]} onClick={() => onChoose(id)}>
          <span>{name}</span>
        </Choice>
      ))}
      {found.length === 0 && (
        <p>
          {wanted ? t.space.sourceNone : t.space.sourceEmpty} {!wanted && <Link to={pathOf('learning')}>{t.nav.learning}</Link>}
        </p>
      )}
    </div>
  )
}

function SourcePanel({ item }: { item: ItemOf<'source'> }) {
  const t = useT()
  const { value: all, failed } = sources.useLoaded()
  if (!all) return failed && <p role="alert">{errorText(t, failed)}</p>
  const source = all.find((one) => one.id === item.source_id)
  if (source && source.read_at !== null) {
    return (
      <div className={css.reading}>
        <Reading key={source.id} source={source} />
      </div>
    )
  }
  return (
    <>
      {item.source_id && <p role="status">{t.space.sourceGone}</p>}
      <ChooseSource all={all} onChoose={(id) => alter<'source'>(item, () => ({ source_id: id }))} />
    </>
  )
}

function SourceTools({ item }: { item: ItemOf<'source'> }) {
  const t = useT()
  const id = item.source_id
  if (!id) return null
  return (
    <>
      <IconButton icon="words" label={t.space.sourceOther} onClick={() => alter<'source'>(item, () => ({ source_id: null }))} />
      <OwnPage to={sourcePath(id)} />
    </>
  )
}

/** What something is called: what it shows, or else its kind. */
export function useTitle(item: SpaceItem): string {
  const t = useT()
  const conversation = useTalk((s) => (s.id && s.id === s.conversation?.id ? s.conversation.title : null))
  const source = sources.use((s) => (item.kind === 'source' ? s.value?.find(({ id }) => id === item.source_id)?.name : undefined))
  const body = bodies.use((s) => (item.kind === 'body' ? s.value?.find(({ id }) => id === item.body_id)?.name : undefined))
  switch (item.kind) {
    case 'core':
      return PRODUCT.name
    case 'talk':
      return (item.conversation_id && conversation) || t.space.kinds.talk
    case 'note':
      return item.text.trimStart().split('\n', 1)[0]!.slice(0, 80) || t.space.kinds.note
    case 'source':
      return source ?? t.space.kinds.source
    case 'body':
      return body ?? (item.body_id ? t.space.kinds.body : t.space.shapes[item.shape])
    default:
      return t.space.kinds[item.kind]
  }
}

/** What moves is drawn again many times a second. What is in it only changes when it shows something else. */
export const Inside = memo(
  function Inside({ item }: { item: SpaceItem }) {
    switch (item.kind) {
      case 'core':
        return <CorePanel />
      case 'talk':
        return <TalkPanel item={item} />
      case 'now':
        return <NowPanel />
      case 'note':
        return <NotePanel item={item} />
      case 'source':
        return <SourcePanel item={item} />
      case 'body':
        return <BodyPanel item={item} />
    }
  },
  (before, now) => showsSame(before.item, now.item),
)

export const Tools = memo(
  function Tools({ item }: { item: SpaceItem }) {
    if (item.kind === 'talk') return <TalkTools item={item} />
    if (item.kind === 'source') return <SourceTools item={item} />
    if (item.kind === 'body') return <BodyTools item={item} />
    return null
  },
  (before, now) => showsSame(before.item, now.item),
)
