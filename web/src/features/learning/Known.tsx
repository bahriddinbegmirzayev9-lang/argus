import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, codeOf, type LearnedOverview, type Note, type Source, type Subject, type Topic } from '../../api/client'
import { say } from '../../app/ui'
import { useMediaQuery } from '../../app/hooks'
import { Button, Select } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { learned, sources } from '../../state/learning'
import { noteFailure } from '../../state/server'
import { useAct } from '../../state/useAct'
import { during } from '../../state/work'
import page from '../page.module.css'
import { Conflicts } from './Conflicts'
import { allNotes, waitingNotes } from './facts'
import css from './Known.module.css'
import { NewNoteDialog, type Beginning } from './NewNoteDialog'
import { NewTestDialog } from './NewTestDialog'
import { NoteList } from './NoteList'
import { placeOf, sourcePath } from './places'
import { TopicMenu } from './TopicMenu'
import { useNotes, type Alter } from './useNotes'

/** Leads from a statement to the words that it rests on. */
function PlaceLink({ note }: { note: Note }) {
  const t = useT()
  if (note.source_id === null) return null
  return (
    <Link to={sourcePath(note.source_id, { n: note.id })}>
      {[t.learning.showPlace, placeOf(t, note)].filter(Boolean).join(': ')}
    </Link>
  )
}

/** Statements that were made since the last comparison. */
function Uncompared({ count, alter }: { count: number; alter: Alter }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const [left, setLeft] = useState(0)
  const compare = () =>
    act(async () => {
      const { uncompared, conflicts } = await during('thinking', alter(api.compareNotes()))
      setLeft(uncompared)
      if (uncompared < count) say(t.learning.compared(conflicts.length))
    })
  if (count === 0) return null
  return (
    <div className={css.uncompared}>
      <p role={busy ? 'status' : undefined}>{busy ? t.learning.comparing : t.learning.uncompared(count)}</p>
      <Button disabled={busy} onClick={() => void compare()}>
        {t.learning.compare}
      </Button>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      {left > 0 && !busy && !failed && <p className={page.muted}>{t.learning.stillHidden}</p>}
    </div>
  )
}

const WAITING = 'waiting'

/** Subjects with their topics, and before them what waits. */
function Topics({
  subjects,
  waiting,
  chosen,
  alter,
  onChoose,
}: {
  subjects: readonly Subject[]
  waiting: number
  chosen: string
  alter: Alter
  onChoose: (topic: string) => void
}) {
  const t = useT()
  const f = useFormats()
  const narrow = useMediaQuery('(max-width: 1240px)')
  if (narrow) {
    return (
      <Select aria-label={t.learning.subjects} value={chosen} onChange={(e) => onChoose(e.target.value)}>
        {waiting > 0 && <option value={WAITING}>{`${t.learning.waiting} (${waiting})`}</option>}
        {subjects.map((subject) => (
          <optgroup key={subject.id} label={subject.name}>
            {subject.topics.map((topic) => (
              <option key={topic.id} value={topic.id}>
                {`${topic.name} (${allNotes(topic.notes)})`}
              </option>
            ))}
          </optgroup>
        ))}
      </Select>
    )
  }
  const entry = (id: string, name: string, count: number, asks: boolean) => (
    <button type="button" aria-current={id === chosen || undefined} data-asks={asks || undefined} onClick={() => onChoose(id)}>
      <span>{name}</span>
      <span className="reading">{f.number(count)}</span>
    </button>
  )
  return (
    <nav className={css.topics} aria-label={t.learning.subjects}>
      {waiting > 0 && entry(WAITING, t.learning.waiting, waiting, true)}
      {subjects.map((subject) => (
        <section key={subject.id}>
          <header>
            <h3>{subject.name}</h3>
            <TopicMenu
              kind="subject"
              id={subject.id}
              name={subject.name}
              count={subject.topics.reduce((sum, topic) => sum + allNotes(topic.notes), 0)}
              alter={alter}
              onGone={() => onChoose('')}
            />
          </header>
          <ul>
            {subject.topics.map((topic) => (
              <li key={topic.id}>{entry(topic.id, topic.name, allNotes(topic.notes), waitingNotes(topic.notes) > 0)}</li>
            ))}
          </ul>
        </section>
      ))}
    </nav>
  )
}

/** What waits for the user, by the source that says it. */
function bySource(notes: readonly Note[], all: readonly Source[]) {
  const groups = new Map<string, Note[]>()
  for (const note of notes) {
    const id = note.source_id ?? ''
    groups.set(id, [...(groups.get(id) ?? []), note])
  }
  return [...groups].map(([id, some]) => ({ id, name: all.find((source) => source.id === id)?.name, notes: some }))
}

function Chosen({
  topic,
  open,
  alter: alterAll,
  onOpen,
  onChoose,
  onAdd,
}: {
  /** Null for what waits. */
  topic: Topic | null
  open: string | null
  alter: Alter
  onOpen: (id: string | null) => void
  onChoose: (topic: string) => void
  onAdd: () => void
}) {
  const t = useT()
  const all = sources.use((s) => s.value) ?? []
  // Something may have changed elsewhere on the page, such as a contradiction that was decided.
  const version = learned.use((s) => s.at)
  const { notes, failed } = useNotes(topic ? { topic_id: topic.id } : { waiting: true }, version)
  const [testing, setTesting] = useState(false)
  useEffect(() => {
    if (open && notes) document.querySelector(`[data-note="${open}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [open, notes])
  if (failed) return <p role="alert">{errorText(t, failed)}</p>
  const shared = { open, alter: alterAll, onOpen, place: (note: Note) => <PlaceLink note={note} /> }
  if (!topic) {
    return (
      <div className={css.chosen}>
        {bySource(notes ?? [], all).map((group) => (
          <section key={group.id}>
            <h2>{group.id ? <Link to={sourcePath(group.id)}>{group.name}</Link> : t.learning.ownWords}</h2>
            <NoteList notes={group.notes} {...shared} />
          </section>
        ))}
      </div>
    )
  }
  const count = allNotes(topic.notes)
  const known = topic.notes.approved > 0 || topic.source_ids.length > 0
  return (
    <div className={css.chosen}>
      <section>
        <header>
          <h2>{topic.name}</h2>
          <TopicMenu
            kind="topic"
            id={topic.id}
            name={topic.name}
            count={count}
            alter={alterAll}
            onGone={(into) => onChoose(into ?? '')}
          />
          <div>
            {known && (
              <Button icon="test" onClick={() => setTesting(true)}>
                {t.learning.test}
              </Button>
            )}
            <Button icon="plus" onClick={onAdd}>
              {t.learning.addNote}
            </Button>
          </div>
        </header>
        {notes?.length === 0 && <p className={page.muted}>{t.learning.topicEmpty}</p>}
        {notes && <NoteList notes={notes} named {...shared} />}
      </section>
      <NewTestDialog open={testing} onClose={() => setTesting(false)} about={{ topic: topic.id }} />
    </div>
  )
}

const totalWaiting = ({ subjects }: LearnedOverview) =>
  subjects.flatMap((subject) => subject.topics).reduce((sum, topic) => sum + waitingNotes(topic.notes), 0)

/** Everything Argus learned, by subject and topic, and where it contradicts itself. */
export function Known() {
  const t = useT()
  const { value: overview, failed } = learned.use()
  const [search, setSearch] = useSearchParams()
  const open = search.get('n')
  const wanted = search.get('t')
  const [beginning, setBeginning] = useState<Beginning | null>(null)
  const alter: Alter = async (change) => {
    const result = await change
    await Promise.all([sources.load(), learned.load()])
    return result
  }

  // A link may name only the statement. Its topic is where it is shown.
  useEffect(() => {
    if (!open || wanted) return
    const leaving = new AbortController()
    api.note(open, leaving.signal).then(
      (note) => setSearch({ t: note.topic_id, n: open }, { replace: true }),
      (error: unknown) => {
        if (leaving.signal.aborted) return
        say(errorText(t, noteFailure(codeOf(error))))
        setSearch({}, { replace: true })
      },
    )
    return () => leaving.abort()
  }, [open, wanted, setSearch, t])

  if (!overview) return failed && <p role="alert">{errorText(t, failed)}</p>
  const { subjects, uncompared } = overview
  const topics = subjects.flatMap((subject) => subject.topics)
  const waiting = totalWaiting(overview)
  const topic = topics.find((one) => one.id === wanted) ?? (waiting > 0 ? null : topics[0])
  const choose = (id: string) => setSearch(id && id !== WAITING ? { t: id } : {}, { replace: true })
  const show = (n: string | null) =>
    setSearch({ ...(topic && { t: topic.id }), ...(n && { n }) }, { replace: true })
  return (
    <div className={css.known}>
      <Conflicts alter={alter} />
      <Uncompared count={uncompared} alter={alter} />
      {topics.length === 0 ? (
        <div className={css.none}>
          <p className={page.muted}>{t.learning.notesNone}</p>
          <Button icon="plus" onClick={() => setBeginning({})}>
            {t.learning.addNote}
          </Button>
        </div>
      ) : (
        <div className={css.sides}>
          <Topics subjects={subjects} waiting={waiting} chosen={topic?.id ?? WAITING} alter={alter} onChoose={choose} />
          {topic !== undefined && (
            <Chosen
              key={topic?.id ?? WAITING}
              topic={topic}
              open={open}
              alter={alter}
              onOpen={show}
              onChoose={choose}
              onAdd={() => setBeginning({ topic_id: topic?.id })}
            />
          )}
        </div>
      )}
      <NewNoteDialog
        beginning={beginning}
        alter={alter}
        onClose={() => setBeginning(null)}
        onAdded={(note) => setSearch({ t: note.topic_id, n: note.id }, { replace: true })}
      />
    </div>
  )
}
