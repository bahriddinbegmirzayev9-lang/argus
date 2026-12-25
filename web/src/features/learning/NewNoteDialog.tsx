import { useId, useState } from 'react'
import { api, type Note, type NoteKind } from '../../api/client'
import { Button, Chosen, Dialog, Select, Switch, TextBox, TextField } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { learned } from '../../state/learning'
import { useAct } from '../../state/useAct'
import memory from '../memory/Memory.module.css'
import page from '../page.module.css'
import css from './Learning.module.css'
import { LONGEST_TOPIC, TopicSelect } from './TopicSelect'
import type { Alter } from './useNotes'

export const LONGEST_NOTE = 1200

/** What the new statement is about: a topic that is there, or one instead of which it counts. */
export interface Beginning {
  topic_id?: string
  corrects?: Note
  /** Begins with the words of the one that it replaces. */
  same?: boolean
}

function Form({ beginning, alter, onAdded }: { beginning: Beginning; alter: Alter; onAdded: (note: Note) => void }) {
  const t = useT()
  const id = useId()
  const { corrects, same } = beginning
  const subjects = learned.use((s) => s.value?.subjects) ?? []
  const [text, setText] = useState(same ? (corrects?.text ?? '') : '')
  const [kind, setKind] = useState<Exclude<NoteKind, 'correction'>>('fact')
  const [topic_id, setTopic] = useState(corrects?.topic_id ?? beginning.topic_id ?? subjects[0]?.topics[0]?.id ?? null)
  const [name, setName] = useState('')
  const [subject_id, setSubject] = useState(subjects[0]?.id ?? '')
  const [localOnly, setLocalOnly] = useState(corrects?.local_only ?? false)
  const { busy, failed, act } = useAct()
  const ready = text.trim() !== '' && (topic_id !== null || name.trim() !== '')
  const { fact, definition, procedure, example } = t.learning.noteKinds

  const add = () =>
    act(async () => {
      const made = await alter(
        api.addNote({
          text: text.trim(),
          kind: corrects && !same ? 'correction' : (corrects?.kind ?? kind),
          quote: null,
          topic_id,
          topic: topic_id === null ? name.trim() : null,
          subject_id: topic_id === null && subject_id ? subject_id : null,
          corrects: corrects?.id ?? null,
          local_only: localOnly,
        }),
      )
      onAdded(made)
    })
  return (
    <form
      className={memory.dialog}
      onSubmit={(e) => {
        e.preventDefault()
        if (ready && !busy) void add()
      }}
    >
      {corrects && !same && <p className={page.muted}>{t.learning.corrects(corrects.text)}</p>}
      <TextBox
        sentence
        data-focus
        aria-label={t.learning.statement}
        maxLength={LONGEST_NOTE}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className={memory.choices}>
        {!corrects && (
          <>
            <span>{t.learning.kind}</span>
            <Chosen label={t.learning.kind} value={kind} names={{ fact, definition, procedure, example }} onChange={setKind} />
          </>
        )}
        <span>{t.learning.topic}</span>
        <TopicSelect value={topic_id} onChange={setTopic} onNew={() => setTopic(null)} />
        {topic_id === null && (
          <div className={css.wide}>
            <TextField
              aria-label={t.learning.newTopic}
              placeholder={t.learning.newTopic}
              maxLength={LONGEST_TOPIC}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            {subjects.length > 0 && (
              <Select aria-label={t.learning.subject} value={subject_id} onChange={(e) => setSubject(e.target.value)}>
                {subjects.map((subject) => (
                  <option key={subject.id} value={subject.id}>
                    {subject.name}
                  </option>
                ))}
                <option value="">{t.learning.newSubject}</option>
              </Select>
            )}
          </div>
        )}
        <div>
          <span id={id}>{t.learning.localModels}</span>
          <small>{t.learning.localModelsHint}</small>
        </div>
        <Switch labelledBy={id} checked={localOnly} disabled={corrects?.local_only} onChange={setLocalOnly} />
      </div>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <p className={page.muted}>{t.learning.addNoteHint}</p>
      <div className={memory.confirm}>
        <Button type="submit" icon="plus" disabled={!ready || busy}>
          {t.learning.add}
        </Button>
      </div>
    </form>
  )
}

/** Something the user knows better than a source, or adds to them. */
export function NewNoteDialog({
  beginning,
  alter,
  onClose,
  onAdded,
}: {
  /** Null while it is closed. */
  beginning: Beginning | null
  alter: Alter
  onClose: () => void
  onAdded: (note: Note) => void
}) {
  const t = useT()
  const title = beginning?.same ? t.learning.keepOwn : beginning?.corrects ? t.learning.correctTitle : t.learning.addNote
  return (
    <Dialog open={beginning !== null} onClose={onClose} title={title}>
      {beginning && (
        <Form
          beginning={beginning}
          alter={alter}
          onAdded={(note) => {
            onClose()
            onAdded(note)
          }}
        />
      )}
    </Dialog>
  )
}
