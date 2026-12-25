import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router'
import { useMediaQuery } from '../../app/hooks'
import { MAIN_FIELD_ID } from '../../app/ui'
import { addFiles, clearDraft, draftOf, LONGEST_TEXT, MOST_FILES, NEW, removeFile, useDraft, writeDraft } from '../../chat/drafts'
import { canTakeScreen, takeScreen } from '../../chat/screenPicture'
import { forgetRefusal, pauseAnswer, send, stopAnswer, tellMore, untilFree, useTalk } from '../../chat/talk'
import { IconButton, Popover } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { useAssistant } from '../../state/assistant'
import { toggleLive, useLive } from '../../state/live'
import { nextModel, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import { useVoice } from '../../state/voice'
import { endVoice, setField, startVoice } from '../../voice/talking'
import { DraftFiles } from './Attachments'
import css from './Composer.module.css'
import { MemorySwitch } from './MemorySwitch'
import { MessageField } from './MessageField'
import { ModelPicker } from './ModelPicker'
import { useFileDrop } from './useFileDrop'
import { LiveStrip } from './LiveStrip'
import { VoiceStrip } from './VoiceStrip'

/** The server fills the model's context up to here, and leaves out what is older. */
const FILLED = 0.75

/** How much of the model's context this conversation takes, as the provider counted it. */
function ContextGauge() {
  const t = useT()
  const f = useFormats()
  const tokens = useTalk((s) => s.conversation?.messages.findLast((m) => m.tokens?.context)?.tokens)
  const model = useServer((s) => s.models)
  const chosen = useSettings((s) => s.model)
  const context = nextModel(model, chosen)?.context
  if (!tokens?.context || !context) return null
  const used = tokens.context
  const share = Math.min(1, used / context)
  const text = t.chat.contextOf(f.number(used), f.number(context))
  return (
    <Popover
      label={t.chat.context}
      button={(opens) => (
        <button
          type="button"
          className={css.gauge}
          data-full={share > FILLED || undefined}
          aria-label={`${t.chat.context}: ${text}`}
          title={`${t.chat.context}: ${text}`}
          {...opens}
        >
          <svg width="20" height="20" viewBox="-10 -10 20 20" fill="none" strokeWidth="2.2" aria-hidden="true">
            <circle r="7.4" opacity="0.28" />
            <circle r="7.4" pathLength="1" strokeDasharray={`${Math.max(0.03, share)} 1`} transform="rotate(-90)" strokeLinecap="round" />
          </svg>
        </button>
      )}
    >
      {() => (
        <div className={css.context}>
          <strong>{text}</strong>
          <p>{t.chat.contextHint}</p>
        </div>
      )}
    </Popover>
  )
}

/** Where messages are written. It stays in place between the start page and a conversation. */
export function Composer({
  place,
  onPage,
  onBegun,
  waits,
}: {
  place: string
  onPage?: (direction: 1 | -1) => void
  /** Where a conversation that has just begun is shown. Usually on a page of its own. */
  onBegun?: (id: string) => void
  /** It is one thing among others, and does not take the focus when it appears. */
  waits?: boolean
}) {
  const t = useT()
  const f = useFormats()
  const navigate = useNavigate()
  const draft = useDraft(place)
  const field = useRef<HTMLTextAreaElement>(null)
  const files = useRef<HTMLInputElement>(null)
  const writing = useTalk((s) => s.live !== null)
  const stopping = useTalk((s) => s.live?.stopping ?? false)
  const resting = useTalk((s) => s.live?.resting ?? false)
  /** It does something besides writing. Then there is something to pause, and to add to. */
  const acting = useTalk((s) => (s.live?.steps.length ?? 0) > 0)
  const refused = useTalk((s) => s.refused)
  const models = useServer((s) => s.models)
  const chosen = useSettings((s) => s.model)
  const touch = useMediaQuery('(pointer: coarse)')
  const voice = useVoice((s) => s.mode)
  const watches = useLive((s) => s.sees !== null || s.starting)
  const [note, setNote] = useState<string | null>(null)
  /** The user tried to send while an answer was being written. */
  const [early, setEarly] = useState(false)
  const [sending, setSending] = useState(false)

  const next = nextModel(models, chosen)
  const blind = next !== null && !next.vision && draft.files.some((file) => file.attachment?.kind === 'image')
  const long = draft.text.length > LONGEST_TEXT
  const something = draft.text.trim() !== '' || draft.files.length > 0
  const ready = something && !blind && !long && !sending && draft.files.every((file) => file.attachment)
  const problem = long
    ? t.chat.tooLong(f.number(draft.text.length), f.number(LONGEST_TEXT))
    : blind
      ? t.chat.noVision(next.label)
      : refused
        ? errorText(t, refused)
        : writing && early
          ? t.errors.busy
          : note

  // On a touch screen this would open the keyboard before the user asked for it.
  useEffect(() => {
    if (!touch && !waits) field.current?.focus({ preventScroll: true })
  }, [place, touch, waits])

  const add = (chosenFiles: File[], folders = 0) => {
    const left = addFiles(place, chosenFiles)
    setNote(folders ? t.chat.folders : left ? t.chat.tooMany(MOST_FILES) : null)
    if (!touch) field.current?.focus()
  }
  const holding = useFileDrop(add)
  const share = async () => {
    try {
      const picture = await takeScreen(t.chat.screenName)
      if (picture) add([picture])
    } catch {
      setNote(t.chat.screenFailed)
    }
  }

  const begun = (id: string) => {
    if (place === NEW && useTalk.getState().id === id) (onBegun ?? ((opened) => void navigate(`/c/${opened}`)))(id)
  }

  /** What was said aloud goes the same way as what was written. If an answer is in its way, that one ends. */
  const sendSpoken = async (text: string) => {
    const { live } = useTalk.getState()
    if (live && !live.stopping && live.steps.length > 0) return tellMore(text)
    if (live) {
      if (!live.stopping) void stopAnswer()
      await untilFree()
    }
    const { text: written, files: chosenFiles, withoutMemory } = draftOf(place)
    const attachments = chosenFiles.flatMap(({ attachment }) => (attachment ? [attachment.id] : []))
    const id = await send({ text, attachments, usesMemory: !withoutMemory, spoken: true })
    if (attachments.length > 0) {
      clearDraft(place)
      if (written) writeDraft(place, written)
    }
    begun(id)
  }
  const spoken = useRef({ place, send: sendSpoken })
  useEffect(() => void (spoken.current = { place, send: sendSpoken }))
  useEffect(
    () =>
      setField({
        write: (text) => {
          const { text: before } = draftOf(spoken.current.place)
          writeDraft(spoken.current.place, before.trim() ? `${before.trimEnd()} ${text}` : text)
        },
        send: (text) => spoken.current.send(text),
      }),
    [],
  )

  /** Files cannot be added to an answer that is being written, only words. */
  const adds = writing && !stopping && draft.files.length === 0 && draft.text.trim() !== '' && !long

  const submit = async () => {
    if (adds && !sending) {
      setSending(true)
      try {
        await tellMore(draft.text.trim())
        clearDraft(place)
      } catch {
        // The reason is shown above the field.
      } finally {
        setSending(false)
      }
      return
    }
    setEarly(writing && something)
    if (!ready || writing) return
    if (voice === 'dictate') endVoice()
    setSending(true)
    setNote(null)
    try {
      const id = await send({
        text: draft.text.trim(),
        attachments: draft.files.map((file) => file.attachment!.id),
        usesMemory: !draft.withoutMemory,
      })
      clearDraft(place)
      begun(id)
    } catch {
      // The reason is shown above the field, and the message is still in it.
    } finally {
      setSending(false)
    }
  }

  return (
    <div className={css.wrap}>
      {problem && (
        <p role="alert" className={css.problem}>
          <Icon name="warning" size={17} />
          {problem}
        </p>
      )}
      <div className={`${css.composer} glass`} data-holding={holding || undefined}>
        <VoiceStrip />
        <LiveStrip />
        {draft.files.length > 0 && (
          <div className={css.files}>
            <DraftFiles files={draft.files} onRemove={(file) => removeFile(place, file)} />
          </div>
        )}
        <MessageField
          field={field}
          id={MAIN_FIELD_ID}
          className={css.field}
          aria-label={t.chat.input}
          placeholder={writing ? t.steps.addHint : place === NEW ? t.chat.placeholder : t.chat.placeholderReply}
          value={draft.text}
          onChange={(e) => {
            writeDraft(place, e.target.value)
            forgetRefusal()
            setEarly(false)
            setNote(null)
          }}
          onSubmit={() => void submit()}
          onKeyDown={(e) => {
            const { state, preview } = useAssistant.getState()
            // While something is going on, Escape stops it. Otherwise it leaves the field.
            if (e.key === 'Escape' && state === 'idle' && !preview) e.currentTarget.blur()
            const fits = e.currentTarget.scrollHeight <= e.currentTarget.clientHeight + 1
            if (onPage && fits && (e.key === 'PageUp' || e.key === 'PageDown')) {
              e.preventDefault()
              onPage(e.key === 'PageUp' ? -1 : 1)
            }
          }}
          onPaste={(e) => {
            const { files: pasted, types } = e.clipboardData
            // Office programs add a picture of the copied text. The text is what was meant.
            if (pasted.length === 0 || types.includes('text/plain')) return
            e.preventDefault()
            add([...pasted])
          }}
        />
        <div className={css.tools}>
          <IconButton icon="attach" label={t.chat.attach} onClick={() => files.current?.click()} />
          <input
            ref={files}
            type="file"
            multiple
            hidden
            onChange={(e) => {
              add([...(e.target.files ?? [])])
              e.target.value = ''
            }}
          />
          {canTakeScreen() && <IconButton icon="computer" label={t.chat.screen} onClick={() => void share()} />}
          <IconButton
            icon="eye"
            active={watches}
            aria-pressed={watches}
            label={watches ? t.live.end : t.live.start}
            onClick={toggleLive}
          />
          <ModelPicker />
          <MemorySwitch place={place} />
          <span className={css.gap} />
          <ContextGauge />
          {writing && acting && !stopping && (
            <IconButton
              icon={resting ? 'play' : 'pause'}
              label={resting ? t.steps.resume : t.steps.pause}
              onClick={() => void pauseAnswer(!resting)}
            />
          )}
          {voice === 'off' && <IconButton icon="mic" label={t.voice.dictate} onClick={() => void startVoice('dictate')} />}
          {writing && adds && (
            <button
              type="button"
              className={css.send}
              aria-label={t.steps.add}
              title={t.steps.add}
              disabled={sending}
              onClick={() => void submit()}
            >
              <Icon name="send" />
            </button>
          )}
          {writing ? (
            <button
              type="button"
              className={css.stop}
              aria-label={t.chat.stop}
              title={t.chat.stop}
              disabled={stopping}
              onClick={() => void stopAnswer()}
            >
              <Icon name="stop" />
            </button>
          ) : !something && voice === 'off' ? (
            <button type="button" className={css.talk} aria-label={t.voice.talk} title={t.voice.talk} onClick={() => void startVoice('talk')}>
              <Icon name="voice" />
            </button>
          ) : (
            <button
              type="button"
              className={css.send}
              aria-label={t.chat.send}
              title={t.chat.send}
              disabled={!ready}
              onClick={() => void submit()}
            >
              <Icon name="send" />
            </button>
          )}
        </div>
      </div>
      {holding &&
        createPortal(
          <div className={css.drop} aria-hidden="true">
            <p>{t.chat.drop}</p>
          </div>,
          document.body,
        )}
    </div>
  )
}
