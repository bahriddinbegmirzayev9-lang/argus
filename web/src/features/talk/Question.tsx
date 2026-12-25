import { memo, useRef, useState } from 'react'
import type { Message } from '../../api/client'
import { LONGEST_TEXT } from '../../chat/drafts'
import { send } from '../../chat/talk'
import { Button, IconButton } from '../../design/controls'
import { useCopy } from '../../design/useCopy'
import { useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { Markdown } from '../../markdown/Markdown'
import { Attachments } from './Attachments'
import { MessageField } from './MessageField'
import css from './thread.module.css'
import { Versions } from './Versions'

/** Longer questions than about this many lines are folded, so that the answers stay in sight. */
const LINES = 14
const isLong = (text: string) =>
  text.split('\n', LINES + 1).reduce((lines, line) => lines + Math.max(1, Math.ceil(line.length / 84)), 0) > LINES

function Editor({ message, onClose }: { message: Message; onClose: () => void }) {
  const t = useT()
  const [text, setText] = useState(message.content)
  const [sending, setSending] = useState(false)
  const ready = !sending && text.length <= LONGEST_TEXT && (text.trim() !== '' || message.attachments.length > 0)
  const submit = async () => {
    if (!ready) return
    setSending(true)
    try {
      await send({ text: text.trim(), attachments: message.attachments.map((file) => file.id), replaces: message })
      onClose()
    } catch {
      setSending(false) // The reason is shown beside the message field.
    }
  }
  return (
    <div className={css.editor}>
      <MessageField
        autoFocus
        aria-label={t.chat.edit}
        value={text}
        onFocus={(e) => e.currentTarget.setSelectionRange(text.length, text.length)}
        onChange={(e) => setText(e.target.value)}
        onSubmit={() => void submit()}
        onKeyDown={(e) => {
          if (e.key !== 'Escape') return
          e.stopPropagation()
          onClose()
        }}
      />
      <div className={css.editorActions}>
        <Button quiet onClick={onClose}>
          {t.chat.cancel}
        </Button>
        <Button icon="send" disabled={!ready} onClick={() => void submit()}>
          {t.chat.send}
        </Button>
      </div>
    </div>
  )
}

/** What the user wrote. `free` is false while an answer is being written here. */
export const Question = memo(function Question({
  message,
  index,
  free,
}: {
  message: Message
  index: string
  free: boolean
}) {
  const t = useT()
  const f = useFormats()
  const [copied, copy] = useCopy()
  const [editing, setEditing] = useState(false)
  const [whole, setWhole] = useState(false)
  const edit = useRef<HTMLButtonElement>(null)
  const long = isLong(message.content)
  // Written text is shown exactly as it was typed. Only code gets its own form.
  const code = message.content.includes('```')
  return (
    <article className={css.question} data-index={index} data-message={message.id} aria-label={t.chat.you}>
      <h2 className="visually-hidden">{t.chat.you}</h2>
      <span className={css.mark} aria-hidden="true" />
      <Attachments files={message.attachments} />
      {editing && free ? (
        <Editor
          message={message}
          onClose={() => {
            setEditing(false)
            // After closing, the keyboard continues where it was.
            window.requestAnimationFrame(() => edit.current?.focus())
          }}
        />
      ) : (
        message.content && (
          <div className={css.slab}>
            <div className={css.written} data-folded={(long && !whole) || undefined} data-plain={!code || undefined}>
              {code ? <Markdown text={message.content} /> : message.content}
            </div>
            {long && (
              <button type="button" className={css.unfold} aria-expanded={whole} onClick={() => setWhole(!whole)}>
                {whole ? t.chat.showLess : t.chat.showAll}
              </button>
            )}
          </div>
        )
      )}
      {!editing && (
        <footer className={css.actions}>
          {message.content && (
            <IconButton
              icon={copied === 'copied' ? 'check' : 'copy'}
              label={copied === 'copied' ? t.chat.copied : copied === 'failed' ? t.chat.copyFailed : t.chat.copy}
              onClick={() => copy(message.content)}
            />
          )}
          {free && <IconButton ref={edit} icon="edit" label={t.chat.edit} onClick={() => setEditing(true)} />}
          <Versions message={message} index={index} disabled={!free} />
          <span className={css.about}>{f.moment(message.created_at)}</span>
        </footer>
      )}
    </article>
  )
})
