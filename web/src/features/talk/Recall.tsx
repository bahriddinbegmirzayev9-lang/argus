import { useState } from 'react'
import { Link } from 'react-router'
import type { Memory, Recalled } from '../../api/client'
import { settleLearned, unlearn } from '../../chat/talk'
import { Button } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { useAct } from '../../state/useAct'
import { givenPath, KNOWN, placeOf } from '../learning/places'
import { memoryPath } from '../memory/path'
import { siteOf } from './Citations'
import { Suggestion } from '../memory/Suggestion'
import css from './Recall.module.css'
import thread from './thread.module.css'

/** What the model was given besides the conversation, folded into one line. */
export function RecallLine({ recalled }: { recalled: Recalled }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  const { memories, passages, notes, contradictions, pages, withheld } = recalled
  if (memories.length + passages.length + notes.length + pages.length + withheld === 0) return null
  const line = [
    memories.length > 0 && t.recall.memories(memories.length),
    passages.length > 0 && t.recall.passages(passages.length),
    notes.length > 0 && t.recall.notes(notes.length),
    contradictions.length > 0 && t.recall.contradictions(contradictions.length),
    pages.length > 0 && t.recall.pages(pages.length),
    withheld > 0 && t.recall.withheldShort(withheld),
  ]
  return (
    <div className={thread.reasoning}>
      <button type="button" className={thread.thinking} aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="chevron" size={14} />
        <span>{line.filter(Boolean).join('. ')}</span>
      </button>
      {open && (
        <div className={css.given}>
          {memories.length > 0 && (
            <ul>
              {memories.map((memory) => (
                <li key={memory.id}>
                  <Link to={memoryPath(memory.id)}>{memory.text}</Link>
                </li>
              ))}
            </ul>
          )}
          {passages.length + notes.length > 0 && (
            <ul>
              {passages.map((passage) => (
                <li key={passage.passage_id}>
                  <span className="reading">{passage.number}</span>
                  <Link to={givenPath(passage)}>{passage.source}</Link>
                  <small>{placeOf(t, passage)}</small>
                </li>
              ))}
              {notes.map((note) => (
                <li key={note.id}>
                  <span className="reading">{note.number}</span>
                  <Link to={givenPath(note)}>{note.text}</Link>
                  <small>{note.source ?? t.recall.ownWords}</small>
                </li>
              ))}
            </ul>
          )}
          {pages.length > 0 && (
            <ul>
              {pages.map((page) => (
                <li key={page.number}>
                  <span className="reading">{page.number}</span>
                  <a href={page.address} target="_blank" rel="noopener noreferrer">
                    {page.title || siteOf(page.address)}
                  </a>
                  <small>{siteOf(page.address)}</small>
                </li>
              ))}
            </ul>
          )}
          {contradictions.length > 0 && (
            <p>
              {contradictions.map(([a, b]) => t.recall.contradict(a, b)).join(' ')} <Link to={KNOWN}>{t.recall.settle}</Link>
            </p>
          )}
          {withheld > 0 && <p>{t.recall.withheld(withheld)}</p>}
        </div>
      )}
    </div>
  )
}

function Remembered({ memory }: { memory: Memory }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  return (
    <div className={css.remembered}>
      <p>
        {t.memory.remembered}: <Link to={memoryPath(memory.id)}>{memory.text}</Link>
      </p>
      <Button quiet disabled={busy} onClick={() => void act(() => unlearn(memory.id))}>
        {t.memory.forget}
      </Button>
      {memory.corrected && <small>{t.memory.instead(memory.corrected)}</small>}
      {failed && <p role="alert">{errorText(t, failed)}</p>}
    </div>
  )
}

/** What the assistant learned from a question, or would like to remember. */
export function Learned({ memories }: { memories: readonly Memory[] }) {
  const t = useT()
  const waiting = memories.filter((memory) => memory.status === 'suggested')
  return (
    <section className={css.learned} aria-label={waiting.length > 0 ? t.memory.suggestions : t.memory.remembered}>
      <span className={thread.mark} data-asks={waiting.length > 0 || undefined} aria-hidden="true" />
      {memories
        .filter((memory) => memory.status !== 'suggested')
        .map((memory) => (
          <Remembered key={memory.id} memory={memory} />
        ))}
      {waiting.length > 0 && <h3>{t.memory.suggestions}</h3>}
      {waiting.map((memory) => (
        <Suggestion key={memory.id} memory={memory} onSettled={(now) => settleLearned(memory.id, now)} />
      ))}
    </section>
  )
}
