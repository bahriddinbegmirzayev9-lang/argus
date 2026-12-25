import { Link } from 'react-router'
import { api, type Note, type NoteConflict } from '../../api/client'
import { Button } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { learned, sources } from '../../state/learning'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { quoteOf } from './facts'
import css from './Known.module.css'
import { notePath, placeOf } from './places'
import type { Alter } from './useNotes'

function Side({ note, busy, onKeep }: { note: Note; busy: boolean; onKeep: () => void }) {
  const t = useT()
  const name = sources.use((s) => s.value?.find((source) => source.id === note.source_id)?.name)
  const quote = quoteOf(note)
  return (
    <div>
      <p>{note.text}</p>
      <small>
        <Link to={notePath(note)}>{name ?? t.learning.ownWords}</Link> {placeOf(t, note)}
      </small>
      {quote && <q>{quote}</q>}
      <Button disabled={busy} onClick={onKeep}>
        {t.learning.thisOne}
      </Button>
    </div>
  )
}

function Conflict({ conflict: { a, b, reason }, alter }: { conflict: NoteConflict; alter: Alter }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const keep = (choice: 'a' | 'b' | 'both') => void act(() => alter(api.settleNotes({ a: a.id, b: b.id, keep: choice })))
  return (
    <li>
      {reason && <p className={page.muted}>{reason}</p>}
      <div className={css.against}>
        <Side note={a} busy={busy} onKeep={() => keep('a')} />
        <Side note={b} busy={busy} onKeep={() => keep('b')} />
      </div>
      <Button quiet disabled={busy} onClick={() => keep('both')}>
        {t.learning.both}
      </Button>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </li>
  )
}

/** What the sources say differently, for the user to decide. */
export function Conflicts({ alter }: { alter: Alter }) {
  const t = useT()
  const conflicts = learned.use((s) => s.value?.conflicts) ?? []
  if (conflicts.length === 0) return null
  return (
    <section className={`${css.conflicts} glass`}>
      <h2>{t.learning.conflicts}</h2>
      <p className={page.muted}>{t.learning.conflictsHint}</p>
      <ul>
        {conflicts.map((conflict) => (
          <Conflict key={`${conflict.a.id} ${conflict.b.id}`} conflict={conflict} alter={alter} />
        ))}
      </ul>
    </section>
  )
}
