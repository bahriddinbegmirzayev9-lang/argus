import { useId, useState } from 'react'
import { api, type Category, type Importance, type Memory } from '../../api/client'
import { Button, Chosen, Dialog, Switch, TextBox } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { memories } from '../../state/memories'
import { useAct } from '../../state/useAct'
import css from './Memory.module.css'
import { LONGEST_MEMORY } from './Suggestion'

function Form({ onAdded, onClose }: { onAdded: (memory: Memory) => void; onClose: () => void }) {
  const t = useT()
  const id = useId()
  const { busy, failed, act } = useAct()
  const [text, setText] = useState('')
  const [category, setCategory] = useState<Category>('person')
  const [importance, setImportance] = useState<Importance>('normal')
  const [localOnly, setLocalOnly] = useState(false)
  const add = () =>
    act(async () => {
      const memory = { text: text.trim(), category, importance, local_only: localOnly, expires_at: null }
      onAdded(await memories.alter(api.addMemory(memory)))
    })
  return (
    <form
      className={css.dialog}
      onSubmit={(e) => {
        e.preventDefault()
        if (text.trim() && !busy) void add()
      }}
    >
      <TextBox
        data-focus
        sentence
        aria-label={t.memory.text}
        placeholder={t.memory.addPlaceholder}
        maxLength={LONGEST_MEMORY}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className={css.choices}>
        <span>{t.memory.recalled}</span>
        <Chosen label={t.memory.recalled} value={importance} names={t.memory.importances} onChange={setImportance} />
        <span>{t.memory.category}</span>
        <Chosen label={t.memory.category} value={category} names={t.memory.categories} onChange={setCategory} />
        <div>
          <span id={id}>{t.memory.localOnly}</span>
          <small>{t.memory.localOnlyHint}</small>
        </div>
        <Switch labelledBy={id} checked={localOnly} onChange={setLocalOnly} />
      </div>
      {failed && (
        <p role="alert" className={css.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <div className={css.confirm}>
        <Button onClick={onClose}>{t.chat.cancel}</Button>
        <Button type="submit" icon="check" disabled={!text.trim() || busy}>
          {t.memory.remember}
        </Button>
      </div>
    </form>
  )
}

export function NewMemoryDialog({
  open,
  onAdded,
  onClose,
}: {
  open: boolean
  onAdded: (memory: Memory) => void
  onClose: () => void
}) {
  const t = useT()
  return (
    <Dialog open={open} onClose={onClose} title={t.memory.add}>
      <Form onAdded={onAdded} onClose={onClose} />
    </Dialog>
  )
}
