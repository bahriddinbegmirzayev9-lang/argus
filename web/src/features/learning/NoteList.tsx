import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { api, type Note } from '../../api/client'
import { say } from '../../app/ui'
import { Button } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { NewNoteDialog, type Beginning } from './NewNoteDialog'
import { isOutdated, isWaiting, NoteItem } from './NoteItem'
import css from './Notes.module.css'
import { knownPath } from './places'
import type { Alter } from './useNotes'

/** What the user has to decide about comes first, then what holds. */
export function NoteList({
  notes,
  open,
  alter,
  ...rest
}: {
  notes: readonly Note[]
  /** The statement that is open now. */
  open: string | null
  named?: boolean
  beside?: boolean
  allPrivate?: boolean
  place: (note: Note) => ReactNode
  alter: Alter
  onOpen: (id: string | null) => void
}) {
  const t = useT()
  const navigate = useNavigate()
  const { busy, failed, act } = useAct()
  const [beginning, setBeginning] = useState<Beginning | null>(null)
  const waiting = notes.filter(isWaiting)
  const outdated = notes.filter(isOutdated)
  const kept = notes.filter((note) => !isWaiting(note) && !isOutdated(note))
  const list = (some: readonly Note[]) => (
    <ul>
      {some.map((note) => (
        <NoteItem key={note.id} note={note} open={note.id === open} alter={alter} onBegin={setBeginning} {...rest} />
      ))}
    </ul>
  )
  const approveAll = () =>
    act(async () => {
      say(t.learning.approved(await alter(api.approveNotes(waiting.map((note) => note.id)))))
    })
  return (
    <div className={css.lists}>
      {waiting.length > 0 && (
        <section className={css.waiting} aria-label={t.learning.waiting}>
          <header>
            <h3>{t.learning.waiting}</h3>
            {waiting.length > 1 && (
              <Button icon="check" disabled={busy} onClick={() => void approveAll()}>
                {t.learning.approveAll(waiting.length)}
              </Button>
            )}
          </header>
          <p className={page.muted}>{t.learning.waitingHint}</p>
          {failed && (
            <p role="alert" className={page.failed}>
              {errorText(t, failed)}
            </p>
          )}
          {list(waiting)}
        </section>
      )}
      {outdated.length > 0 && (
        <section aria-label={t.learning.outdatedGroup}>
          <header>
            <h3>{t.learning.outdatedGroup}</h3>
          </header>
          {list(outdated)}
        </section>
      )}
      {kept.length > 0 && list(kept)}
      <NewNoteDialog
        beginning={beginning}
        alter={alter}
        onClose={() => setBeginning(null)}
        onAdded={(note) =>
          say(t.learning.corrected, { label: t.recall.show, run: () => void navigate(knownPath({ t: note.topic_id, n: note.id })) })
        }
      />
    </div>
  )
}
