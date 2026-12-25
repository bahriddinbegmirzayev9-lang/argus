import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { api, type ErrorCode, type Source } from '../../api/client'
import { pathOf } from '../../app/destinations'
import { useInView, useMediaQuery } from '../../app/hooks'
import { Button, Segmented } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { safeUrl } from '../../markdown/Markdown'
import { sources, useLearning, workOf } from '../../state/learning'
import { quizzes } from '../../state/quizzes'
import { openSound, play, seek, useSound } from '../../state/sound'
import page from '../page.module.css'
import { Panel } from '../Page'
import { factsOf, gapsOf, hostOf, KIND_ICONS } from './facts'
import type { Back } from './Frame'
import { NoteList } from './NoteList'
import { placesOf } from './parts'
import { testPath } from './places'
import { Player, saidAt, SmallPlayer } from './Player'
import { Reader, type ReaderHandle } from './Reader'
import { Results } from './Results'
import { TextScale } from './Scale'
import css from './Source.module.css'
import { SourceMenu } from './SourceMenu'
import { troubleOf, UseSwitch } from './SourceRow'
import { Steps } from './Steps'
import { useNotes } from './useNotes'
import { useSourceText } from './useSourceText'

/** Another view of the page, on a screen without room for both. */
type View = 'notes' | 'text'

function Opened({ source }: { source: Source }) {
  const t = useT()
  const f = useFormats()
  const navigate = useNavigate()
  const [search, setSearch] = useSearchParams()
  const narrow = useMediaQuery('(max-width: 1240px)')
  const works = useLearning((s) => s.works)
  const tests = quizzes.use((s) => s.value)?.filter((quiz) => quiz.source_id === source.id) ?? []
  const work = workOf(source, works)
  const { id, read_at, study } = source
  const { value: text, failed } = useSourceText(source)
  const { notes, failed: notesFailed, alter } = useNotes({ source_id: id }, `${read_at} ${study?.state} ${study?.since}`)

  const open = search.get('n')
  const note = open === null ? undefined : notes?.find((one) => one.id === open)
  const wanted = note?.passage_id ?? (Number(search.get('p')) || null)
  const [view, setView] = useState<View>(search.has('p') || search.has('n') ? 'text' : 'notes')
  const [at, setAt] = useState<number | null>(null)
  const reader = useRef<ReaderHandle>(null)
  const [player, playerSeen] = useInView()

  const passages = useMemo(() => text?.passages ?? [], [text])
  const places = useMemo(() => placesOf(source, passages), [source, passages])
  const onOpen = useCallback((n: string | null) => setSearch(n === null ? {} : { n }, { replace: true }), [setSearch])
  // While it was hidden, nothing in it could be brought into view.
  useEffect(() => {
    if (view === 'text') reader.current?.find()
  }, [view])
  const go = (passage: number) => {
    setView('text')
    setAt(passage)
    // On a narrow screen the text is only shown after this.
    requestAnimationFrame(() => reader.current?.go(passage))
  }
  const { sound, duration_ms } = source
  useEffect(() => openSound(sound ? api.soundUrl(id) : null), [id, sound, read_at])
  // Opened at one place of a recording, it can be heard from there.
  const start = passages.find((passage) => passage.id === wanted)?.start_ms ?? null
  useEffect(() => {
    if (start !== null && !useSound.getState().playing) seek(start)
  }, [start, wanted])
  const said = useSound((s) => (s.ms > 0 || s.playing ? saidAt(passages, s.ms) : null))
  const playing = useSound((s) => s.playing)
  const onPlace = useCallback(
    (passage: number) => {
      setAt(passage)
      // Without sound, a recording stands where its text is being read.
      const { start_ms } = passages.find((one) => one.id === passage) ?? {}
      if (duration_ms !== null && !sound && typeof start_ms === 'number') seek(start_ms)
    },
    [passages, sound, duration_ms],
  )
  const onHear = useCallback((ms: number) => {
    seek(ms)
    play()
  }, [])
  /** Moves a recording, and its text with it. */
  const onSeek = (ms: number) => {
    seek(ms)
    const at = saidAt(passages, ms)
    if (at !== null) reader.current?.hear(at)
    else {
      const passage = passages.findLast(({ start_ms }) => start_ms !== null && start_ms <= ms)
      if (passage) reader.current?.go(passage.id)
    }
  }
  const gaps = gapsOf(t, source)
  const trouble = work ? null : troubleOf(t, source)
  const address = source.address && safeUrl(source.address)
  const learnedNothing = notes?.length === 0
  return (
    <>
      <header className={css.head}>
        <Link to={pathOf('learning')} state={{ from: id } satisfies Back}>
          <Icon name="chevron" size={16} />
          {t.learning.back}
        </Link>
        <div>
          <Icon name={KIND_ICONS[source.kind]} size={26} />
          <h1 tabIndex={-1}>{source.name}</h1>
          <UseSwitch source={source} />
          <SourceMenu source={source} onRemoved={() => void navigate(pathOf('learning'))} />
        </div>
        <p>
          {[
            source.author,
            ...factsOf(t, f, source).filter((fact) => !address || fact !== hostOf(source.address!)),
            read_at !== null && t.learning.used(source.used_count),
          ]
            .filter(Boolean)
            .join(', ')}
          {address && (
            <a href={address} target="_blank" rel="noreferrer" title={t.learning.onWeb}>
              {hostOf(address)}
            </a>
          )}
        </p>
        {trouble && <p className={page.failed}>{trouble}</p>}
      </header>
      {text &&
        (source.duration_ms !== null ? (
          <Player ref={player} source={source} pictures={text.pictures} work={work} places={places} notes={notes ?? []} onSeek={onSeek} />
        ) : (
          passages.length > 0 && (
            <TextScale source={source} work={work} passages={passages} places={places} notes={notes ?? []} at={at ?? wanted} onGo={go} />
          )
        ))}
      <Steps source={source} work={work} />
      {narrow && passages.length > 0 && (
        <Segmented<View>
          label={source.name}
          value={view}
          options={[
            { value: 'notes', label: t.learning.learnedFrom },
            { value: 'text', label: t.learning.says },
          ]}
          onChange={setView}
        />
      )}
      <div className={css.sides} data-view={view}>
        <section className={`${css.reader} glass`} aria-label={t.learning.says} aria-busy={!text && !failed}>
          {!narrow && <h2>{t.learning.says}</h2>}
          {failed && <p role="alert">{errorText(t, failed)}</p>}
          {text && (
            <Reader
              text={text}
              wanted={wanted}
              quote={note?.quote ?? null}
              said={said}
              playing={playing}
              handle={reader}
              onPlace={onPlace}
              onHear={source.sound ? onHear : null}
            />
          )}
          {source.sound && !playerSeen && <SmallPlayer source={source} />}
        </section>
        <div className={css.beside}>
          <section className={css.learned} aria-label={t.learning.learnedFrom}>
            {!narrow && <h2>{t.learning.learnedFrom}</h2>}
            {notesFailed && <p role="alert">{errorText(t, notesFailed)}</p>}
            {learnedNothing && !work && (
              <p className={page.muted}>{source.studied > 0 ? t.learning.nothingWorth : t.learning.beforeStudy}</p>
            )}
            {notes && notes.length > 0 && (
              <NoteList
                notes={notes}
                open={open}
                beside={!narrow}
                allPrivate={source.local_only}
                alter={alter}
                onOpen={onOpen}
                place={() =>
                  narrow && (
                    <Button quiet icon="search" onClick={() => setView('text')}>
                      {t.learning.showPlace}
                    </Button>
                  )
                }
              />
            )}
          </section>
          {gaps.length > 0 && (
            <Panel title={t.learning.gaps}>
              <ul className={page.list}>
                {gaps.map((gap) => (
                  <li key={gap}>{gap}</li>
                ))}
              </ul>
            </Panel>
          )}
          {tests.length > 0 && (
            <Panel title={t.learning.testsAbout}>
              <ul className={css.tests}>
                {tests.map((quiz) => (
                  <li key={quiz.id}>
                    <Link to={testPath(quiz.id)}>{t.learning.tests.questions(quiz.items)}</Link>
                    <Results quiz={quiz} />
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      </div>
    </>
  )
}

function Missing({ failed }: { failed: ErrorCode }) {
  const t = useT()
  return (
    <header className={css.head}>
      <Link to={pathOf('learning')}>
        <Icon name="chevron" size={16} />
        {t.learning.back}
      </Link>
      <h1 tabIndex={-1}>{errorText(t, failed)}</h1>
    </header>
  )
}

/** One source: what it says, beside what Argus learned from it. */
export function SourcePage() {
  const { id = '' } = useParams()
  const { value: all, failed } = sources.use()
  const source = all?.find((one) => one.id === id)
  return (
    <div className={page.scroll} data-scroller>
      <div className={page.page} data-wide>
        {/* Another source is another page: nothing of the last one stays. */}
        {source ? <Opened key={id} source={source} /> : (all ?? failed) && <Missing failed={failed ?? 'not_found'} />}
      </div>
    </div>
  )
}
