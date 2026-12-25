import { useState } from 'react'
import { useNavigate } from 'react-router'
import type { QuizKind } from '../../api/client'
import { Button, Check, Dialog, Segmented, Select } from '../../design/controls'
import { useT } from '../../i18n'
import { learned, sources } from '../../state/learning'
import { compose } from '../../state/quizzes'
import { useServer } from '../../state/server'
import { LANGUAGES, useSettings, type Language } from '../../state/settings'
import memory from '../memory/Memory.module.css'
import page from '../page.module.css'
import css from './Learning.module.css'
import { TESTS } from './places'
import { useWorker } from './Steps'

const NUMBERS = [5, 10, 15, 20]
const KINDS = ['choice', 'short', 'exercise'] as const satisfies readonly QuizKind[]

export type About = { source: string } | { topic: string }

function Form({ about, onDone }: { about?: About; onDone: () => void }) {
  const t = useT()
  const navigate = useNavigate()
  const all = (sources.use((s) => s.value) ?? []).filter((source) => source.passages > 0)
  const subjects = learned.use((s) => s.value?.subjects) ?? []
  const topics = subjects.flatMap((subject) => subject.topics).filter((topic) => topic.source_ids.length > 0)
  const first = about ?? (all[0] ? { source: all[0].id } : null)
  const [chosen, setChosen] = useState(first && ('source' in first ? `source ${first.source}` : `topic ${first.topic}`))
  const [count, setCount] = useState(5)
  const [kinds, setKinds] = useState<readonly QuizKind[]>(['choice', 'short'])
  const [language, setLanguage] = useState<Language>(useSettings((s) => s.language))
  const [what, id] = chosen?.split(' ') ?? []
  const source = what === 'source' ? all.find((one) => one.id === id) : undefined
  const topic = what === 'topic' ? topics.find((one) => one.id === id) : undefined
  const localOnly = source?.local_only ?? topic?.source_ids.every((one) => all.find((s) => s.id === one)?.local_only) ?? false
  const worker = useWorker(localOnly)
  const known = useServer((s) => s.models !== null)
  const name = source?.name ?? topic?.name
  const ready = name !== undefined && kinds.length > 0 && worker !== null
  const write = () => {
    if (!ready) return
    onDone()
    void navigate(TESTS)
    void compose({ source_id: source?.id ?? null, topic_id: topic?.id ?? null, count, kinds: [...kinds], language, model: worker.id }, name)
  }
  return (
    <form
      className={memory.dialog}
      onSubmit={(e) => {
        e.preventDefault()
        write()
      }}
    >
      <div className={css.test}>
        <span>{t.learning.tests.about}</span>
        <Select data-focus aria-label={t.learning.tests.about} value={chosen ?? ''} onChange={(e) => setChosen(e.target.value)}>
          <optgroup label={t.learning.tests.sources}>
            {all.map((one) => (
              <option key={one.id} value={`source ${one.id}`}>
                {one.name}
              </option>
            ))}
          </optgroup>
          {topics.length > 0 && (
            <optgroup label={t.learning.tests.topics}>
              {topics.map((one) => (
                <option key={one.id} value={`topic ${one.id}`}>
                  {one.name}
                </option>
              ))}
            </optgroup>
          )}
        </Select>
        <span>{t.learning.tests.number}</span>
        <Segmented
          label={t.learning.tests.number}
          value={count}
          options={NUMBERS.map((n) => ({ value: n, label: String(n) }))}
          onChange={setCount}
        />
        <span>{t.learning.tests.language}</span>
        <Select aria-label={t.learning.tests.language} value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
          {LANGUAGES.map((one) => (
            <option key={one} value={one}>
              {t.creator.languages[one]}
            </option>
          ))}
        </Select>
        <div className={css.kinds}>
          {KINDS.map((kind) => (
            <Check
              key={kind}
              checked={kinds.includes(kind)}
              onChange={(on) => setKinds(KINDS.filter((one) => (one === kind ? on : kinds.includes(one))))}
            >
              {t.learning.tests.kinds[kind]}
            </Check>
          ))}
        </div>
      </div>
      {known && (
        <p className={page.muted}>
          {worker ? t.learning.tests.writer(worker.local ? t.learning.someLocal : worker.label) : t.errors.no_models}
        </p>
      )}
      <div className={memory.confirm}>
        <Button type="submit" icon="test" disabled={!ready}>
          {t.learning.tests.write}
        </Button>
      </div>
    </form>
  )
}

/** Has questions written about a source or a topic. */
export function NewTestDialog({ open, about, onClose }: { open: boolean; about?: About; onClose: () => void }) {
  const t = useT()
  return (
    <Dialog open={open} onClose={onClose} title={t.learning.tests.title}>
      <Form about={about} onDone={onClose} />
    </Dialog>
  )
}
