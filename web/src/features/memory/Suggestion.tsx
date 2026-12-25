import { useState } from 'react'
import { api, type Memory } from '../../api/client'
import { Button, TextBox } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { useAct } from '../../state/useAct'
import css from './Suggestion.module.css'

/** The longest memory the server accepts. */
export const LONGEST_MEMORY = 600

/** Something worth remembering. Nothing is kept until the user says so. */
export function Suggestion({ memory, onSettled }: { memory: Memory; onSettled: (now: Memory | null) => void }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  /** Null while the words are not being changed. */
  const [text, setText] = useState<string | null>(null)
  const accept = () => void act(async () => onSettled(await api.acceptMemory(memory.id, text?.trim() ?? null)))
  const refuse = () => void act(() => api.removeMemory(memory.id).then(() => onSettled(null)))
  return (
    <form
      className={css.suggestion}
      onSubmit={(e) => {
        e.preventDefault()
        if (!busy && text?.trim() !== '') accept()
      }}
    >
      {text === null ? (
        <p>{memory.text}</p>
      ) : (
        <TextBox
          autoFocus
          sentence
          aria-label={t.memory.text}
          maxLength={LONGEST_MEMORY}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== 'Escape') return
            e.stopPropagation()
            setText(null)
          }}
        />
      )}
      {memory.replaces && <small>{t.memory.instead(memory.replaces.text)}</small>}
      {failed && <p role="alert">{errorText(t, failed)}</p>}
      <div>
        <Button type="submit" icon="check" disabled={busy || text?.trim() === ''}>
          {t.memory.remember}
        </Button>
        {text === null ? (
          <>
            <Button quiet icon="edit" disabled={busy} onClick={() => setText(memory.text)}>
              {t.chat.edit}
            </Button>
            <Button quiet disabled={busy} onClick={refuse}>
              {t.memory.refuse}
            </Button>
          </>
        ) : (
          <Button quiet disabled={busy} onClick={() => setText(null)}>
            {t.chat.cancel}
          </Button>
        )}
      </div>
    </form>
  )
}
