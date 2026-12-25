import { useState } from 'react'
import { Link } from 'react-router'
import { api, type NoteHit, type SourceHits } from '../../api/client'
import { Button } from '../../design/controls'
import { Marked } from '../../design/SearchField'
import { errorText, useT } from '../../i18n'
import { useTyped } from '../../state/useTyped'
import css from './Learning.module.css'
import { notePath, placeOf, sourcePath } from './places'

function InSource({ found: { source_id, name, hits } }: { found: SourceHits }) {
  const t = useT()
  return (
    <li>
      <Link to={sourcePath(source_id)}>
        <Marked parts={name} />
      </Link>
      <ul>
        {hits.map((hit) => (
          <li key={hit.passage_id}>
            <Link to={sourcePath(source_id, { p: hit.passage_id })}>
              <span>
                <Marked parts={hit.fragments} />
              </span>
              <small>{placeOf(t, hit, hit.fragments.map((part) => part.text).join(''))}</small>
            </Link>
          </li>
        ))}
      </ul>
    </li>
  )
}

/** So many statements leave the sources in view. */
const FIRST = 5

function InKnowledge({ notes }: { notes: readonly NoteHit[] }) {
  const t = useT()
  const [all, setAll] = useState(false)
  return (
    <section>
      <h2>{t.learning.parts.known}</h2>
      <ul>
        {(all ? notes : notes.slice(0, FIRST)).map(({ note, fragments }) => (
          <li key={note.id}>
            <Link to={notePath(note)}>
              <span>
                <Marked parts={fragments} />
              </span>
              <small>{t.learning.noteKinds[note.kind]}</small>
            </Link>
          </li>
        ))}
      </ul>
      {!all && notes.length > FIRST && (
        <Button quiet onClick={() => setAll(true)}>
          {t.history.more}
        </Button>
      )}
    </section>
  )
}

/** What the library says about some words: what was learned first, then the texts themselves. */
export function Found({ text }: { text: string }) {
  const t = useT()
  const search = useTyped(text, api.searchLibrary)
  if (!search) return null
  if (!search.value) return <p role="alert">{errorText(t, search.failed ?? 'internal')}</p>
  const { sources, notes } = search.value
  if (sources.length + notes.length === 0) return <p role="status">{t.learning.nothing(search.text)}</p>
  return (
    <div className={css.found}>
      {notes.length > 0 && <InKnowledge key={search.text} notes={notes} />}
      {sources.length > 0 && (
        <section>
          <h2>{t.learning.parts.library}</h2>
          <ul className={css.hits}>
            {sources.map((found) => (
              <InSource key={found.source_id} found={found} />
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
