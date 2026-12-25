import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, type SearchResult, type Summary } from '../../api/client'
import { useActivity } from '../../chat/activity'
import { list, listMore, useLibrary } from '../../chat/library'
import { Button, Segmented, Select } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { Marked, SearchField } from '../../design/SearchField'
import { errorText, useT, type Dictionary } from '../../i18n'
import { sameDay, useFormats } from '../../i18n/formats'
import { useServer } from '../../state/server'
import { useTyped } from '../../state/useTyped'
import { Page } from '../Page'
import { ConversationMenu } from './ConversationMenu'
import css from './Conversations.module.css'

const DAY = 86_400_000

/** Newest first, under headings people would use themselves. */
function byAge(items: readonly Summary[], t: Dictionary): [string, Summary[]][] {
  const now = Date.now()
  const age = (item: Summary) => {
    if (item.pinned) return t.history.pinned
    if (sameDay(item.updated_at, now)) return t.history.today
    if (sameDay(item.updated_at, now - DAY)) return t.history.yesterday
    return now - item.updated_at < 7 * DAY ? t.history.week : t.history.older
  }
  const groups = new Map<string, Summary[]>()
  for (const item of items) {
    const name = age(item)
    groups.set(name, [...(groups.get(name) ?? []), item])
  }
  return [...groups]
}

function Row({ item }: { item: Summary }) {
  const t = useT()
  const f = useFormats()
  const running = useActivity((s) => s.runs.some((run) => run.conversation_id === item.id)) || item.running
  return (
    <li className={css.row}>
      <Link to={`/c/${item.id}`}>
        <span className={css.title}>{item.title}</span>
        <span className={css.preview}>{item.preview}</span>
      </Link>
      {item.group && (
        <span className={css.group}>
          <Icon name="group" size={15} />
          {item.group}
        </span>
      )}
      <span className={css.time} data-running={running || undefined}>
        {running ? t.states.answering : f.moment(item.updated_at)}
      </span>
      <ConversationMenu conversation={item} />
    </li>
  )
}

function Found({ result }: { result: SearchResult }) {
  const t = useT()
  const f = useFormats()
  const { conversation, title, hits } = result
  return (
    <li className={css.found}>
      <Link to={`/c/${conversation.id}`} className={css.title}>
        <Marked parts={title} />
      </Link>
      {hits.length > 0 && (
        <ul>
          {hits.map((hit) => (
            <li key={hit.message_id}>
              <Link to={`/c/${conversation.id}?m=${hit.message_id}`}>
                {/* The same marks as in a conversation: hollow asks, solid answers. */}
                <i data-role={hit.role} aria-hidden="true" />
                <span>
                  <span className="visually-hidden">{hit.role === 'user' ? t.chat.you : t.chat.answer}: </span>
                  <Marked parts={hit.fragments} />
                </span>
                <span className={css.time}>{f.moment(hit.created_at)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}

function Results({ text }: { text: string }) {
  const t = useT()
  const search = useTyped(text, api.search)
  if (!search) return null
  if (!search.value) return <p role="alert">{errorText(t, search.failed ?? 'internal')}</p>
  if (search.value.length === 0) return <p role="status">{t.history.nothing(search.text)}</p>
  return (
    <ul className={css.results}>
      {search.value.map((result) => (
        <Found key={result.conversation.id} result={result} />
      ))}
    </ul>
  )
}

function Everything() {
  const t = useT()
  const { filter, items, next, groups, failed } = useLibrary()
  return (
    <>
      <div className={css.filters}>
        <Segmented
          label={t.history.show}
          value={filter.archived ? 'archive' : 'active'}
          options={[
            { value: 'active', label: t.history.active },
            { value: 'archive', label: t.history.archive },
          ]}
          onChange={(value) => void list({ ...filter, archived: value === 'archive' })}
        />
        {(groups.length > 0 || filter.group) && (
          <Select
            aria-label={t.history.everyGroup}
            value={filter.group ?? ''}
            onChange={(e) => void list({ ...filter, group: e.target.value || null })}
          >
            <option value="">{t.history.everyGroup}</option>
            {groups.map((g) => (
              <option key={g.name} value={g.name}>
                {g.name} ({g.count})
              </option>
            ))}
          </Select>
        )}
      </div>
      {failed && <p role="alert">{errorText(t, failed)}</p>}
      {items?.length === 0 && !failed && (
        <div className={css.nothing}>
          <p>{filter.archived ? t.history.emptyArchive : t.history.empty}</p>
          {!filter.archived && (
            <Link to="/">
              <Icon name="new" size={18} />
              {t.shell.newChat}
            </Link>
          )}
        </div>
      )}
      {items && items.length > 0 && (
        <div className={css.ages}>
          {byAge(items, t).map(([name, group]) => (
            <section key={name} className={css.age}>
              <h2>{name}</h2>
              <ul>
                {group.map((item) => (
                  <Row key={item.id} item={item} />
                ))}
              </ul>
            </section>
          ))}
          {next && <Button onClick={() => void listMore()}>{t.history.more}</Button>}
        </div>
      )}
    </>
  )
}

export function Conversations() {
  const t = useT()
  const [text, setText] = useState('')
  const query = text.trim()
  const online = useServer((s) => s.online)
  const runs = useActivity((s) => s.runs)
  // Again after the server was away, and when an answer in the background changes the order.
  useEffect(() => {
    if (online) void list()
  }, [online, runs])
  return (
    <Page title={t.nav.conversations} lead={t.history.lead}>
      <SearchField label={t.history.search} value={text} onChange={setText} />
      {query ? <Results text={query} /> : <Everything />}
    </Page>
  )
}
