import { useEffect, useState } from 'react'
import type { JournalEntry } from '../../api/client'
import { Button, IconButton } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { takeBack } from '../../state/creator'
import { loadJournal, loadOlder, useJournal } from '../../state/journal'
import { useServer } from '../../state/server'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { Panel } from '../Page'
import css from './Creator.module.css'
import { fieldName, valueText } from './values'

const WORDS = ['text', 'cues']

/** What has a name that may be told. Of a memory the journal knows only that there was one. */
const NAMED = /^(?:sources?|notes?|conflict|topic|model|folder|code)_/

/** What the change was about. */
function Subject({ entry }: { entry: JournalEntry }) {
  const t = useT()
  const f = useFormats()
  const { action, subject, details } = entry
  if (action === 'rule_changed') {
    const words = details.find((change) => change.field === 'text')
    return (
      <>
        <p className={css.before}>{words?.before}</p>
        <p>{words?.after}</p>
      </>
    )
  }
  if (action.startsWith('rule_')) return subject && <p>{subject}</p>
  // A thing with a new name stands there with both.
  const named = NAMED.test(action) && subject && !details.some((change) => change.field === 'name' || change.field === 'into')
  const tool = action.startsWith('step_') && subject ? fieldName(t, subject) : null
  return (
    <>
      {named && <p>{subject}</p>}
      {tool && <p>{tool}</p>}
      {details.map(({ field, before, after }, i) => {
        const name = fieldName(t, field)
        return (
          name && (
            <p key={i}>
              {name}
              {/* Of words it is only known that they changed. */}
              {(before !== null || after !== null || !WORDS.includes(field)) && (
                <>
                  : {before !== null && <span className={css.before}>{valueText(t, f, field, before)}</span>}{' '}
                  {valueText(t, f, field, after)}
                </>
              )}
            </p>
          )
        )
      })}
    </>
  )
}

/** Entries that say one thing together: the changes of one command, or the same thing done several times in a row. */
interface Group {
  entries: [JournalEntry, ...JournalEntry[]]
  /** Only how many there were matters, because they look the same. */
  alike: boolean
}

const looksAlike = (entry: JournalEntry) =>
  entry.action.startsWith('memor') && entry.details.length === 0 && !entry.undoable && !entry.command

function grouped(entries: readonly JournalEntry[]): Group[] {
  const groups: Group[] = []
  for (const entry of entries) {
    const last = groups.at(-1)
    const [first] = last?.entries ?? []
    const alike = looksAlike(entry)
    const joins = alike
      ? last?.alike && first?.action === entry.action && first.actor === entry.actor
      : entry.command !== null && first?.command === entry.command && first.at - entry.at < 5000
    if (joins) last!.entries.push(entry)
    else groups.push({ entries: [entry], alike })
  }
  return groups
}

function Change({ entry, count, on }: { entry: JournalEntry; count: number; on: boolean }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const title = t.creator.actions[entry.action]
  return (
    <div className={css.change} data-undone={entry.undone || undefined}>
      <div>
        <strong>
          {title}
          {count > 1 && <small> {t.creator.times(count)}</small>}
          {entry.undone && <small> {t.creator.undone}</small>}
        </strong>
        <Subject entry={entry} />
        {failed && (
          <p role="alert" className={page.failed}>
            {errorText(t, failed)}
          </p>
        )}
      </div>
      {on && entry.undoable && !entry.undone && (
        <IconButton
          icon="undo"
          label={`${t.creator.undo}: ${title}`}
          disabled={busy}
          onClick={() => void act(() => takeBack(entry))}
        />
      )}
    </div>
  )
}

function Entry({ group: { entries, alike }, on }: { group: Group; on: boolean }) {
  const t = useT()
  const f = useFormats()
  const [first] = entries
  return (
    <li data-undone={entries.every((entry) => entry.undone) || undefined}>
      {first.command && <q>{first.command}</q>}
      {alike ? (
        <Change entry={first} count={entries.length} on={on} />
      ) : (
        // The newest entry comes first in the journal. Within a command the order is as it was carried out.
        entries.toReversed().map((entry) => <Change key={entry.id} entry={entry} count={1} on={on} />)
      )}
      <small>
        {t.creator.actors[first.actor]}, {f.moment(first.at)}
      </small>
    </li>
  )
}

const FIRST = 8
const MORE = 20

/** Everything that was changed, by whom and when. */
export function Journal({ on }: { on: boolean }) {
  const t = useT()
  const { entries, next, failed } = useJournal()
  const online = useServer((s) => s.online)
  const [room, setRoom] = useState(FIRST)
  useEffect(() => {
    if (online !== false) void loadJournal()
  }, [online])
  const groups = grouped(entries ?? [])
  const more = () => {
    if (groups.length < room + MORE && next) void loadOlder()
    setRoom(room + MORE)
  }
  return (
    <Panel title={t.creator.journal}>
      <p className={page.muted}>{entries?.length === 0 ? t.creator.journalNone : t.creator.journalHint}</p>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <ol className={css.journal}>
        {groups.slice(0, room).map((group) => (
          <Entry key={group.entries[0].id} group={group} on={on} />
        ))}
      </ol>
      {(next ?? groups.length > room) && <Button onClick={more}>{t.history.more}</Button>}
    </Panel>
  )
}
