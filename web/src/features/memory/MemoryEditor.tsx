import { useEffect, useId, useState } from 'react'
import { Link } from 'react-router'
import { api, type FormerMemory, type Memory, type MemoryChange } from '../../api/client'
import { say } from '../../app/ui'
import { Confirm } from '../../design/Confirm'
import { Button, Chosen, Select, Switch, TextBox, TextField } from '../../design/controls'
import { errorText, useT, type Dictionary } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { memories } from '../../state/memories'
import { useAct } from '../../state/useAct'
import css from './Memory.module.css'
import { LONGEST_MEMORY } from './Suggestion'

const DAY = 86_400_000
const LIFETIMES = [30, 90, 365] as const
const MOST_CUES = 40

const lifetimeName = (t: Dictionary, days: (typeof LIFETIMES)[number]) => t.memory.lifetimes[`days${days}`]

/** How long something is kept, counted from now. */
export function Lifetime({
  label,
  days,
  until,
  onChange,
}: {
  label: string
  days: number | null
  /** A date that was set earlier. */
  until?: number | null
  onChange: (days: 30 | 90 | 365 | null) => void
}) {
  const t = useT()
  const f = useFormats()
  return (
    <Select
      aria-label={label}
      value={until ? 'until' : String(days)}
      onChange={(e) => onChange(LIFETIMES.find((n) => String(n) === e.target.value) ?? null)}
    >
      {until && (
        <option value="until" disabled>
          {t.memory.until(f.day(until, t))}
        </option>
      )}
      <option value="null">{t.memory.lifetimes.forever}</option>
      {LIFETIMES.map((n) => (
        <option key={n} value={n}>
          {lifetimeName(t, n)}
        </option>
      ))}
    </Select>
  )
}

const cuesOf = (text: string) =>
  [...new Set(text.split(',').map((cue) => cue.trim()).filter(Boolean))].slice(0, MOST_CUES)

/** The words of a memory, and those that bring it to mind. They are saved together. */
function Words({ memory, onSave }: { memory: Memory; onSave: (wanted: MemoryChange) => Promise<unknown> }) {
  const t = useT()
  const before = { text: memory.text, cues: (memory.cues ?? []).join(', ') }
  const [now, setNow] = useState(before)
  const changed: MemoryChange = {
    ...(now.text.trim() !== before.text && { text: now.text.trim() }),
    ...(now.cues !== before.cues && { cues: cuesOf(now.cues) }),
  }
  const id = useId()
  return (
    <form
      className={css.words}
      onSubmit={(e) => {
        e.preventDefault()
        if (now.text.trim() && Object.keys(changed).length > 0) void onSave(changed)
      }}
    >
      <TextBox
        sentence
        aria-label={t.memory.text}
        maxLength={LONGEST_MEMORY}
        value={now.text}
        onChange={(e) => setNow({ ...now, text: e.target.value })}
      />
      <label htmlFor={id}>{t.memory.cues}</label>
      <TextField
        id={id}
        aria-describedby={`${id}-hint`}
        maxLength={2000}
        placeholder={memory.cues === null ? t.memory.cuesWaiting : undefined}
        value={now.cues}
        onChange={(e) => setNow({ ...now, cues: e.target.value })}
      />
      <p id={`${id}-hint`}>{t.memory.cuesHint}</p>
      {Object.keys(changed).length > 0 && (
        <div>
          <Button type="submit" icon="check" disabled={!now.text.trim()}>
            {t.history.save}
          </Button>
          <Button quiet onClick={() => setNow(before)}>
            {t.chat.cancel}
          </Button>
        </div>
      )}
    </form>
  )
}

/** What the memory said before. */
function History({ memory, onBringBack }: { memory: Memory; onBringBack: (former: number) => void }) {
  const t = useT()
  const f = useFormats()
  const [former, setFormer] = useState<FormerMemory[] | null>(null)
  const { failed, act } = useAct()
  useEffect(() => {
    let current = true
    void act(async () => {
      const found = await api.memoryHistory(memory.id)
      if (current) setFormer(found)
    })
    return () => {
      current = false
    }
  }, [act, memory.id, memory.former])
  return (
    <div className={css.history}>
      <h4>{t.memory.earlier}</h4>
      {failed && <p role="alert">{errorText(t, failed)}</p>}
      <ul>
        {former?.map((version) => (
          <li key={version.id}>
            <p>{version.text}</p>
            <small>{t.memory.until(f.moment(version.until))}</small>
            <Button quiet icon="undo" onClick={() => onBringBack(version.id)}>
              {t.memory.bringBack}
            </Button>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Everything about one memory. Choices take effect at once, words when they are saved. */
export function MemoryEditor({ memory }: { memory: Memory }) {
  const t = useT()
  const f = useFormats()
  const id = useId()
  const { failed, act } = useAct()
  const [asking, setAsking] = useState(false)
  const change = (wanted: MemoryChange) => act(() => memories.alter(api.changeMemory(memory.id, wanted)))
  return (
    <div className={css.editor}>
      <Words key={`${memory.text}\n${memory.cues?.join()}`} memory={memory} onSave={change} />
      {failed && (
        <p role="alert" className={css.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <div className={css.choices}>
        <span>{t.memory.recalled}</span>
        <Chosen
          label={t.memory.recalled}
          value={memory.importance}
          names={t.memory.importances}
          onChange={(importance) => void change({ importance })}
        />
        <span>{t.memory.category}</span>
        <Chosen
          label={t.memory.category}
          value={memory.category}
          names={t.memory.categories}
          onChange={(category) => void change({ category })}
        />
        <span>{t.memory.keep}</span>
        <Lifetime
          label={t.memory.keep}
          days={null}
          until={memory.expires_at}
          onChange={(days) => void change({ expires_at: days && Date.now() + days * DAY })}
        />
        <div>
          <span id={`${id}-local`}>{t.memory.localOnly}</span>
          <small>{t.memory.localOnlyHint}</small>
        </div>
        <Switch labelledBy={`${id}-local`} checked={memory.local_only} onChange={(local_only) => void change({ local_only })} />
        <span id={`${id}-use`}>{t.memory.inUse}</span>
        <Switch
          labelledBy={`${id}-use`}
          checked={memory.status === 'active'}
          onChange={(use) => void change({ status: use ? 'active' : 'paused' })}
        />
      </div>
      <div className={css.origin}>
        {memory.quote && (
          <p>
            {t.memory.said}: <q>{memory.quote}</q>
          </p>
        )}
        {memory.conversation && <Link to={`/c/${memory.conversation.id}`}>{t.memory.openConversation}</Link>}
        <p>
          {[
            `${t.memory.source[memory.source]}, ${f.moment(memory.created_at)}`,
            memory.updated_at > memory.created_at + 1000 && `${t.memory.changed}: ${f.moment(memory.updated_at)}`,
            memory.used_at ? `${t.memory.used(memory.used_count)}, ${f.moment(memory.used_at)}` : t.memory.used(0),
          ]
            .filter(Boolean)
            .join('. ')}
        </p>
      </div>
      {memory.former > 0 && (
        <History
          memory={memory}
          onBringBack={(former) => void act(() => memories.alter(api.bringMemoryBack(memory.id, former)))}
        />
      )}
      <Button quiet icon="trash" className={css.remove} onClick={() => setAsking(true)}>
        {t.memory.remove}
      </Button>
      <Confirm
        open={asking}
        title={t.memory.removeTitle}
        action={t.memory.remove}
        onClose={() => setAsking(false)}
        onConfirm={async () => {
          await memories.alter(api.removeMemory(memory.id))
          say(t.memory.gone)
        }}
      >
        <p>{t.memory.removeText}</p>
        <p>{t.memory.inBackups}</p>
      </Confirm>
    </div>
  )
}
