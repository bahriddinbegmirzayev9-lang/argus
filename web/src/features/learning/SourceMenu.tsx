import { useId, useRef, useState } from 'react'
import { api, codeOf, type Source, type SourceChange } from '../../api/client'
import { say } from '../../app/ui'
import { Confirm } from '../../design/Confirm'
import { Button, Choice, Dialog, IconButton, Popover, Select, TextField } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { learned, sources, watchWork } from '../../state/learning'
import { noteFailure } from '../../state/server'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import css from './Learning.module.css'
import { LONGEST_TOPIC } from './TopicSelect'
import { reloadAll } from './useNotes'

const LONGEST_NAME = 160
const NEW = 'new'

export function NameForm({
  label,
  name,
  longest,
  onSave,
}: {
  label: string
  name: string
  longest: number
  onSave: (name: string) => Promise<unknown>
}) {
  const t = useT()
  const [text, setText] = useState(name)
  const { busy, failed, act } = useAct()
  return (
    <form
      className={css.rename}
      onSubmit={(e) => {
        e.preventDefault()
        if (text.trim() && !busy) void act(() => onSave(text.trim()))
      }}
    >
      <TextField
        data-focus
        aria-label={label}
        maxLength={longest}
        value={text}
        onFocus={(e) => e.currentTarget.select()}
        onChange={(e) => setText(e.target.value)}
      />
      <Button type="submit" disabled={busy || !text.trim()}>
        {t.history.save}
      </Button>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </form>
  )
}

/** Puts a source into a subject, which can be a new one. */
function SubjectForm({ source, onDone }: { source: Source; onDone: () => void }) {
  const t = useT()
  const id = useId()
  const subjects = learned.use((s) => s.value?.subjects) ?? []
  const [chosen, setChosen] = useState(source.subject_id ?? '')
  const [name, setName] = useState('')
  const { busy, failed, act } = useAct()
  const save = () =>
    act(async () => {
      let subject_id: string | null = chosen || null
      if (chosen === NEW) {
        const { subjects: now } = await api.addSubject(name.trim())
        // One with this name may have been there already.
        const plain = name.trim().toLowerCase()
        subject_id = (now.find((subject) => subject.name.toLowerCase() === plain) ?? now.at(-1))?.id ?? null
      }
      await api.changeSource(source.id, { subject_id })
      await reloadAll()
      onDone()
    })
  return (
    <form
      className={css.subject}
      onSubmit={(e) => {
        e.preventDefault()
        if (!busy && (chosen !== NEW || name.trim())) void save()
      }}
    >
      <Select data-focus aria-label={t.learning.subject} value={chosen} onChange={(e) => setChosen(e.target.value)}>
        <option value="">{t.learning.withoutSubject}</option>
        {subjects.map((subject) => (
          <option key={subject.id} value={subject.id}>
            {subject.name}
          </option>
        ))}
        <option value={NEW}>{t.learning.newSubject}</option>
      </Select>
      {chosen === NEW && (
        <TextField
          id={id}
          autoFocus
          aria-label={t.learning.newSubject}
          placeholder={t.learning.name}
          maxLength={LONGEST_TOPIC}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      )}
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <Button type="submit" disabled={busy || (chosen === NEW && !name.trim())}>
        {t.history.save}
      </Button>
    </form>
  )
}

/** Everything that can be done with a source as a whole. */
export function SourceMenu({ source, onRemoved }: { source: Source; onRemoved?: () => void }) {
  const t = useT()
  const [asking, setAsking] = useState<'rename' | 'subject' | 'remove' | null>(null)
  const picker = useRef<HTMLInputElement>(null)
  const { id, name, local_only, kind } = source
  const fromFile = source.address === null && kind !== 'explanation'
  const doing = (work: Promise<unknown>) =>
    work.catch((error: unknown) => say(errorText(t, noteFailure(codeOf(error)))))
  const change = (wanted: SourceChange) => doing(sources.alter(api.changeSource(id, wanted)))
  const readAgain = (reading: Promise<Source>) => doing(sources.alter(reading).then(() => watchWork()))
  return (
    <>
      <Popover
        label={t.history.actions}
        button={(opens) => <IconButton icon="more" label={`${t.history.actions}: ${name}`} {...opens} />}
      >
        {(close) => {
          const then = (run: () => void) => () => {
            close()
            run()
          }
          return (
            <>
              <Choice icon="edit" onClick={then(() => setAsking('rename'))}>
                {t.learning.rename}
              </Choice>
              <Choice icon="group" onClick={then(() => setAsking('subject'))}>
                {t.learning.subject}
              </Choice>
              {(source.original || !fromFile) && (
                <Choice icon="again" onClick={then(() => void readAgain(api.readSource(id)))}>
                  {t.learning.readAgain}
                </Choice>
              )}
              {fromFile && (
                <Choice icon="upload" onClick={then(() => picker.current?.click())}>
                  {t.learning.replace}
                </Choice>
              )}
              {source.original && fromFile && (
                <a className={css.save} href={api.originalUrl(id)} download onClick={close}>
                  <Icon name="download" size={18} />
                  {t.learning.original}
                </a>
              )}
              <Choice
                icon={local_only ? 'cloud' : 'computer'}
                onClick={then(() => void change({ local_only: !local_only }))}
              >
                {local_only ? t.learning.allowAll : t.learning.allowLocal}
              </Choice>
              <Choice icon="trash" danger onClick={then(() => setAsking('remove'))}>
                {t.learning.remove}
              </Choice>
            </>
          )
        }}
      </Popover>
      <input
        ref={picker}
        type="file"
        hidden
        aria-label={t.learning.replace}
        onChange={(e) => {
          const [file] = e.target.files ?? []
          e.target.value = ''
          if (file) void readAgain(api.replaceSource(id, file))
        }}
      />
      <Dialog open={asking === 'rename'} onClose={() => setAsking(null)} title={t.learning.rename}>
        <NameForm
          label={t.learning.name}
          name={name}
          longest={LONGEST_NAME}
          onSave={(wanted) => sources.alter(api.changeSource(id, { name: wanted })).then(() => setAsking(null))}
        />
      </Dialog>
      <Dialog open={asking === 'subject'} onClose={() => setAsking(null)} title={t.learning.subject}>
        <SubjectForm source={source} onDone={() => setAsking(null)} />
      </Dialog>
      <Confirm
        open={asking === 'remove'}
        title={t.learning.removeTitle}
        action={t.learning.remove}
        onClose={() => setAsking(null)}
        onConfirm={async () => {
          await api.removeSource(id)
          onRemoved?.()
          await reloadAll()
        }}
      >
        <p>{t.learning.removeText(name)}</p>
        <p>{t.memory.inBackups}</p>
      </Confirm>
    </>
  )
}
