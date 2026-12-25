import { useState, type ReactNode } from 'react'
import { api, type Note, type NoteChange } from '../../api/client'
import { say } from '../../app/ui'
import { Confirm } from '../../design/Confirm'
import { Button, Chosen, Dialog, IconButton, TextBox } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { learned, sources } from '../../state/learning'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { quoteOf } from './facts'
import css from './Notes.module.css'
import { LONGEST_NOTE, type Beginning } from './NewNoteDialog'
import { placeOf } from './places'
import { NameForm } from './SourceMenu'
import { LONGEST_TOPIC, topicNamed, TopicSelect } from './TopicSelect'
import type { Alter } from './useNotes'

/** A statement that the user still has to decide about, for the first time or again. */
export const isWaiting = (note: Note) => note.status === 'draft' && !note.outdated
export const isOutdated = (note: Note) => note.outdated && note.status !== 'paused'

/** Words, kind and topic are saved together. For a suggestion, saving is also the approval. */
function Editor({ note, onSave, onCancel }: { note: Note; onSave: (wanted: NoteChange) => Promise<boolean>; onCancel: () => void }) {
  const t = useT()
  const [text, setText] = useState(note.text)
  const [kind, setKind] = useState(note.kind)
  const [topic_id, setTopic] = useState(note.topic_id)
  const [naming, setNaming] = useState(false)
  const subject = learned.use((s) => s.value?.subjects.find((one) => one.topics.some((topic) => topic.id === note.topic_id)))
  const waiting = note.status === 'draft'
  return (
    <form
      className={css.editor}
      onSubmit={(e) => {
        e.preventDefault()
        if (text.trim()) void onSave({ text: text.trim(), kind, topic_id, ...(waiting && { status: 'approved' }) })
      }}
    >
      <TextBox
        sentence
        autoFocus
        aria-label={t.learning.statement}
        maxLength={LONGEST_NOTE}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div>
        <Chosen label={t.learning.kind} value={kind} names={t.learning.noteKinds} onChange={setKind} />
        <TopicSelect value={topic_id} onChange={setTopic} onNew={subject && (() => setNaming(true))} />
      </div>
      <div>
        <Button type="submit" icon="check" disabled={!text.trim()}>
          {waiting ? t.learning.approve : t.history.save}
        </Button>
        <Button quiet onClick={onCancel}>
          {t.chat.cancel}
        </Button>
      </div>
      {subject && (
        <Dialog open={naming} onClose={() => setNaming(false)} title={t.learning.newTopic}>
          <NameForm
            label={t.learning.newTopic}
            name=""
            longest={LONGEST_TOPIC}
            onSave={async (name) => {
              const made = await topicNamed(subject.id, name)
              await learned.load()
              if (made) setTopic(made)
              setNaming(false)
            }}
          />
        </Dialog>
      )}
    </form>
  )
}

/** One statement. It opens to show what it rests on, and what can be done with it. */
export function NoteItem({
  note,
  open,
  named,
  beside,
  allPrivate,
  place,
  alter,
  onOpen,
  onBegin,
}: {
  note: Note
  open: boolean
  /** Says which source it comes from. */
  named?: boolean
  /** The words that it rests on are shown beside it, so they need not be repeated. */
  beside?: boolean
  /** Already said about everything here: only models on this computer see it. */
  allPrivate?: boolean
  /** Leads to those words. */
  place: (note: Note) => ReactNode
  alter: Alter
  onOpen: (id: string | null) => void
  /** Begins another statement instead of this one. */
  onBegin: (beginning: Beginning) => void
}) {
  const t = useT()
  const source = sources.use((s) => (named ? s.value?.find((one) => one.id === note.source_id)?.name : undefined))
  const { busy, failed, act } = useAct()
  const [editing, setEditing] = useState(false)
  const [asking, setAsking] = useState(false)
  const { id, status, source_id } = note
  const waiting = isWaiting(note)
  const outdated = isOutdated(note)
  const quote = quoteOf(note)
  const change = (wanted: NoteChange) => act(() => alter(api.changeNote(id, wanted)))
  const facts = [
    t.learning.noteKinds[note.kind],
    source_id === null ? t.learning.ownWords : (source ?? placeOf(t, note)),
    outdated && t.learning.outdated,
    status === 'paused' && t.learning.paused,
    note.edited && t.learning.edited,
    note.agree > 0 && t.learning.agree(note.agree),
    note.local_only && !allPrivate && t.learning.onlyHere,
  ]
  return (
    <li
      className={css.note}
      data-note={id}
      data-waiting={waiting || outdated || undefined}
      data-off={status === 'paused' || undefined}
      data-open={open || undefined}
    >
      <button type="button" className={css.said} aria-expanded={open} onClick={() => onOpen(open ? null : id)}>
        <i aria-hidden="true" />
        <span>
          <span>{note.text}</span>
          <small>{facts.filter(Boolean).join(', ')}</small>
        </span>
      </button>
      {waiting && (
        <div className={css.decide}>
          <IconButton
            icon="check"
            label={`${t.learning.approve}: ${note.text}`}
            disabled={busy}
            onClick={() => void act(() => alter(api.approveNotes([id])))}
          />
          <IconButton
            icon="close"
            label={`${t.learning.refuse}: ${note.text}`}
            disabled={busy}
            onClick={() => void act(() => alter(api.removeNotes([id])))}
          />
        </div>
      )}
      {open && (
        <div className={css.open}>
          {editing ? (
            <Editor
              note={note}
              onCancel={() => setEditing(false)}
              onSave={async (wanted) => {
                const done = await change(wanted)
                if (done) setEditing(false)
                return done
              }}
            />
          ) : (
            <>
              {quote && !beside && (
                <p className={css.quote}>{note.kind === 'correction' ? t.learning.corrects(quote) : <q>{quote}</q>}</p>
              )}
              {!note.outdated && place(note)}
              <div className={css.actions}>
                {outdated ? (
                  <Button quiet icon="words" onClick={() => onBegin({ corrects: note, same: true })}>
                    {t.learning.keepOwn}
                  </Button>
                ) : (
                  <Button quiet icon="edit" onClick={() => setEditing(true)}>
                    {t.chat.edit}
                  </Button>
                )}
                {!waiting && !outdated && (
                  <Button
                    quiet
                    icon={status === 'paused' ? 'again' : 'close'}
                    disabled={busy}
                    onClick={() => void change({ status: status === 'paused' ? 'approved' : 'paused' })}
                  >
                    {status === 'paused' ? t.learning.resume : t.learning.pause}
                  </Button>
                )}
                {source_id !== null && !outdated && status !== 'paused' && (
                  <Button quiet icon="warning" onClick={() => onBegin({ corrects: note })}>
                    {t.learning.wrongSource}
                  </Button>
                )}
                {!waiting && (
                  <Button quiet icon="trash" onClick={() => setAsking(true)}>
                    {t.learning.remove}
                  </Button>
                )}
              </div>
            </>
          )}
        </div>
      )}
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <Confirm
        open={asking}
        title={t.learning.removeNoteTitle}
        action={t.learning.remove}
        onClose={() => setAsking(false)}
        onConfirm={async () => {
          await alter(api.removeNotes([id]))
          onOpen(null)
          say(t.learning.removed)
        }}
      >
        <p>{note.text}</p>
        {source_id !== null && <p>{t.learning.removeNoteText}</p>}
        <p>{t.memory.inBackups}</p>
      </Confirm>
    </li>
  )
}
