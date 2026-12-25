import { useEffect, useState } from 'react'
import { useLocation } from 'react-router'
import type { Source } from '../../api/client'
import { errorText, useT } from '../../i18n'
import { SearchField } from '../../design/SearchField'
import { isOpen, learned, seenNews, sources, useLearning, workOf } from '../../state/learning'
import page from '../page.module.css'
import { Abilities } from './Abilities'
import { Found } from './Found'
import type { Back } from './Frame'
import css from './Learning.module.css'
import { Known, Ongoing, Troubles } from './Ongoing'
import { SourceRow } from './SourceRow'
import { Teach } from './Teach'

/** In the order of the subjects. What has none comes last. */
function bySubject(all: readonly Source[], subjects: readonly { id: string; name: string }[]) {
  const groups = subjects
    .map(({ id, name }) => ({ id, name, sources: all.filter((source) => source.subject_id === id) }))
    .filter((group) => group.sources.length > 0)
  const known = new Set(subjects.map((subject) => subject.id))
  const rest = all.filter((source) => source.subject_id === null || !known.has(source.subject_id))
  return rest.length > 0 ? [...groups, { id: null, name: null, sources: rest }] : groups
}

function Sources({ all }: { all: readonly Source[] }) {
  const t = useT()
  const works = useLearning((s) => s.works)
  const subjects = learned.use((s) => s.value?.subjects) ?? []
  const from = (useLocation().state as Back | null)?.from
  useEffect(() => {
    if (from) document.querySelector<HTMLElement>(`[data-source="${from}"] a`)?.focus({ preventScroll: true })
  }, [from])
  const groups = bySubject(all, subjects)
  return groups.map(({ id, name, sources: inIt }) => (
    <section key={id} className={css.group}>
      {/* While nothing has a subject yet, there is nothing to tell apart. */}
      {(name !== null || groups.length > 1) && <h2>{name ?? t.learning.withoutSubject}</h2>}
      <ul>
        {inIt.map((source) => (
          <SourceRow key={source.id} source={source} work={workOf(source, works)} />
        ))}
      </ul>
    </section>
  ))
}

/** Everything there is to learn from. */
export function Library() {
  const t = useT()
  const { value: all, failed } = sources.use()
  const [text, setText] = useState('')
  const query = text.trim()
  const news = useLearning((s) => s.news)
  useEffect(() => {
    // It can be seen here.
    if (news.length > 0) seenNews((item) => item.what !== 'quiz')
  }, [news])
  if (!all) return failed && <p role="alert">{errorText(t, failed)}</p>

  // What was never read is not something that Argus knows, so it does not stand among the others.
  const read = all.filter((source) => source.read_at !== null)
  const unread = all.filter((source) => source.read_at === null && !isOpen(source.reading))
  return (
    <div className={page.beside}>
      <div className={css.main}>
        <Teach />
        <Ongoing all={all} />
        <Known all={all} />
        <Troubles unread={unread} />
        {read.length > 0 && <SearchField label={t.learning.search} value={text} onChange={setText} />}
        {query ? <Found text={query} /> : <Sources all={read} />}
        {all.length === 0 && <p className={page.muted}>{t.learning.empty}</p>}
      </div>
      <div className={page.stack}>
        <Abilities />
      </div>
    </div>
  )
}
