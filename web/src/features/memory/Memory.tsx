import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, type Category, type Memory, type MemoryConflict, type Trial } from '../../api/client'
import { Button, Segmented, Select } from '../../design/controls'
import { Marked, SearchField } from '../../design/SearchField'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { finds, plain } from '../../i18n/plain'
import { memories, useMemories } from '../../state/memories'
import { nextModel, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import { useAct } from '../../state/useAct'
import { useTyped } from '../../state/useTyped'
import { givenPath, placeOf } from '../learning/places'
import page from '../page.module.css'
import { Page, Panel } from '../Page'
import { Care, Policy } from './Aside'
import css from './Memory.module.css'
import { MemoryEditor } from './MemoryEditor'
import { NewMemoryDialog } from './NewMemoryDialog'
import { Sky, StarMark } from './Sky'
import { SKY } from './stars'
import { Suggestion } from './Suggestion'

const LONGEST_QUESTION = 2000

/** Two memories that cannot both be true. */
function Conflict({ conflict, all }: { conflict: MemoryConflict; all: ReadonlyMap<string, Memory> }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const { a, b, reason } = conflict
  const keep = (choice: 'a' | 'b' | 'both') => void act(() => memories.alter(api.settleConflict({ a, b, keep: choice })))
  return (
    <li>
      {reason && <p className={css.reason}>{reason}</p>}
      {(['a', 'b'] as const).map((side) => {
        const memory = all.get(conflict[side])
        return (
          memory && (
            <div key={side}>
              <StarMark memory={memory} />
              <p>{memory.text}</p>
              <Button disabled={busy} onClick={() => keep(side)}>
                {t.memory.keepThis}
              </Button>
            </div>
          )
        )
      })}
      <Button quiet disabled={busy} onClick={() => keep('both')}>
        {t.memory.both}
      </Button>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </li>
  )
}

function Row({ memory, open, onToggle }: { memory: Memory; open: boolean; onToggle: () => void }) {
  const t = useT()
  const f = useFormats()
  const about = [
    memory.importance === 'high' && t.memory.importances.high,
    memory.status === 'paused' && t.memory.paused,
    memory.local_only && t.memory.localOnly,
    memory.expires_at && t.memory.until(f.day(memory.expires_at, t)),
  ].filter(Boolean)
  return (
    <li id={`memory-${memory.id}`} className={css.row} data-open={open || undefined}>
      <button type="button" aria-expanded={open} onClick={onToggle}>
        <StarMark memory={memory} />
        <span>
          <span className={css.text}>{memory.text}</span>
          {/* While it is open, everything stands below. A line that comes and goes would move what is being clicked. */}
          {!open && about.length > 0 && <small>{about.join(', ')}</small>}
        </span>
        <time dateTime={new Date(memory.created_at).toISOString()}>{f.moment(memory.created_at)}</time>
      </button>
      {open && <MemoryEditor memory={memory} />}
    </li>
  )
}

/** What a model would be given for a question. */
function TrialResult({ trial, all }: { trial: Trial; all: ReadonlyMap<string, Memory> }) {
  const t = useT()
  const none = trial.memories.length + trial.passages.length + trial.notes.length === 0
  return (
    <div className={css.trial}>
      <p role="status">{none ? t.memory.trialNothing : t.memory.trialFor(trial.model)}</p>
      <ul>
        {trial.memories.map((found) => {
          const memory = all.get(found.id)
          return (
            <li key={found.id}>
              {memory && <StarMark memory={memory} />}
              <div>
                {found.text}
                <small>{found.always ? t.memory.always : t.memory.foundBy(found.found_by.join(', '))}</small>
              </div>
            </li>
          )
        })}
        {trial.notes.map((note) => (
          <li key={note.id}>
            <span className="reading">{note.number}</span>
            <div>
              <Link to={givenPath(note)}>{note.text}</Link>
              <small>{[note.source ?? t.recall.ownWords, placeOf(t, note)].filter(Boolean).join(', ')}</small>
            </div>
          </li>
        ))}
        {trial.passages.map((passage) => (
          <li key={passage.passage_id}>
            <span className="reading">{passage.number}</span>
            <div>
              <Link to={givenPath(passage)}>{passage.source}</Link>
              <small>{placeOf(t, passage, passage.fragments.map((part) => part.text).join(''))}</small>
              <p>
                <Marked parts={passage.fragments} />
              </p>
            </div>
          </li>
        ))}
      </ul>
      {trial.withheld > 0 && <p>{t.recall.withheld(trial.withheld)}</p>}
    </div>
  )
}

/** Shown only when there is something in it. */
const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className={`${css.attention} glass`}>
    <h2>{title}</h2>
    {children}
  </section>
)

export function MemoryPage() {
  const t = useT()
  const { value: overview, at, failed } = useMemories()
  const [search, setSearch] = useSearchParams()
  const open = search.get('m')
  const [text, setText] = useState('')
  const [mode, setMode] = useState<'find' | 'try'>('find')
  const [category, setCategory] = useState<Category | 'all'>('all')
  const [adding, setAdding] = useState(false)
  const query = text.trim()

  const models = useServer((s) => s.models)
  const chosen = useSettings((s) => s.model)
  const model = nextModel(models, chosen)?.id ?? null
  const ask = useCallback((question: string) => api.recall(question, model), [model])
  const trial = useTyped(mode === 'try' ? query : '', ask)
  const lit = useMemo(() => trial?.value && new Set(trial.value.memories.map((memory) => memory.id)), [trial])

  const { kept, suggested, all, words } = useMemo(() => {
    const everything = overview?.memories ?? []
    return {
      kept: everything.filter((m) => m.status !== 'suggested').sort((a, b) => b.created_at - a.created_at),
      suggested: everything.filter((m) => m.status === 'suggested'),
      all: new Map(everything.map((m) => [m.id, m])),
      words: new Map(everything.map((m) => [m.id, plain([m.text, ...(m.cues ?? [])].join(' '))])),
    }
  }, [overview])
  const matches = useCallback(
    (memory: Memory) =>
      (category === 'all' || memory.category === category) &&
      (mode === 'try' || !query || finds(words.get(memory.id) ?? '', query)),
    [category, mode, query, words],
  )
  const shown = kept.filter(matches)
  const present = SKY.filter((c) => kept.some((memory) => memory.category === c))

  const show = useCallback((id: string | null) => setSearch(id ? { m: id } : {}, { replace: true }), [setSearch])
  /** From the map or a link: the memory may be hidden by what is searched for. */
  const reveal = (id: string) => {
    setText('')
    setMode('find')
    setCategory('all')
    show(id)
  }
  const loaded = overview !== null
  useEffect(() => {
    if (open && loaded) document.getElementById(`memory-${open}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [open, loaded])

  return (
    <Page title={t.nav.memory} lead={t.memory.lead} wide>
      {failed && !overview && <p role="alert">{errorText(t, failed)}</p>}
      {overview && (
        <div className={page.beside}>
          <div className={css.main}>
            <SearchField
              icon={mode === 'try' ? 'conversations' : 'search'}
              label={mode === 'try' ? t.memory.tryPlaceholder : t.memory.search}
              longest={mode === 'try' ? LONGEST_QUESTION : 200}
              value={text}
              onChange={setText}
            >
              <Segmented
                label={t.memory.field}
                value={mode}
                options={[
                  { value: 'find', label: t.memory.find },
                  { value: 'try', label: t.memory.try },
                ]}
                onChange={setMode}
              />
            </SearchField>

            {mode === 'try' ? (
              <>
                {!query && <p className={css.quiet}>{t.memory.tryHint}</p>}
                {trial?.failed && <p role="alert">{errorText(t, trial.failed)}</p>}
                {trial?.value && <TrialResult trial={trial.value} all={all} />}
              </>
            ) : (
              <>
                {!query && suggested.length > 0 && (
                  <Section title={t.memory.suggestions}>
                    <ul className={css.suggested}>
                      {suggested.map((memory) => (
                        <li key={memory.id} id={`memory-${memory.id}`}>
                          <StarMark memory={memory} />
                          <Suggestion memory={memory} onSettled={() => void memories.load()} />
                        </li>
                      ))}
                    </ul>
                  </Section>
                )}
                {!query && overview.conflicts.length > 0 && (
                  <Section title={t.memory.conflicts}>
                    <ul className={css.conflicts}>
                      {overview.conflicts.map((conflict) => (
                        <Conflict key={`${conflict.a} ${conflict.b}`} conflict={conflict} all={all} />
                      ))}
                    </ul>
                  </Section>
                )}
                <div className={css.bar}>
                  {present.length > 1 && (
                    <Select
                      aria-label={t.memory.category}
                      value={category}
                      onChange={(e) => setCategory(present.find((c) => c === e.target.value) ?? 'all')}
                    >
                      <option value="all">{`${t.memory.all} (${kept.length})`}</option>
                      {present.map((c) => (
                        <option key={c} value={c}>
                          {`${t.memory.categories[c]} (${kept.filter((memory) => memory.category === c).length})`}
                        </option>
                      ))}
                    </Select>
                  )}
                  <Button icon="plus" onClick={() => setAdding(true)}>
                    {t.memory.add}
                  </Button>
                </div>
                {overview.working && (
                  <p role="status" className={css.quiet}>
                    {t.memory.working}
                  </p>
                )}
                {kept.length === 0 && <p className={css.quiet}>{t.memory.empty}</p>}
                {kept.length > 0 && shown.length === 0 && <p role="status">{t.memory.nothing(query)}</p>}
                <ul className={css.list} aria-label={t.memory.count(shown.length)}>
                  {shown.map((memory) => (
                    <Row
                      key={memory.id}
                      memory={memory}
                      open={memory.id === open}
                      onToggle={() => show(memory.id === open ? null : memory.id)}
                    />
                  ))}
                </ul>
              </>
            )}
          </div>

          <div className={css.aside}>
            {overview.memories.length > 0 && (
              <Panel>
                <Sky
                  memories={overview.memories}
                  now={at}
                  lit={mode === 'try' ? (lit ?? null) : null}
                  matches={matches}
                  open={open}
                  onOpen={reveal}
                  onCategory={(wanted) => {
                    setMode('find')
                    setCategory(wanted)
                  }}
                />
              </Panel>
            )}
            <Policy policy={overview.policy} />
            <Care overview={overview} />
          </div>
        </div>
      )}
      <NewMemoryDialog
        open={adding}
        onClose={() => setAdding(false)}
        onAdded={(memory) => {
          setAdding(false)
          reveal(memory.id)
        }}
      />
    </Page>
  )
}
