import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import type { QuizSummary } from '../../api/client'
import { Button, IconButton } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { seenNews, sources, useLearning } from '../../state/learning'
import { dismissQuiz, quizzes, useQuizzing } from '../../state/quizzes'
import page from '../page.module.css'
import strip from './Coverage.module.css'
import css from './Learning.module.css'
import { NewTestDialog } from './NewTestDialog'
import { testPath } from './places'
import { Results } from './Results'

function Row({ quiz }: { quiz: QuizSummary }) {
  const t = useT()
  const f = useFormats()
  return (
    <li className={css.row}>
      <Icon name="test" />
      <div>
        <Link to={testPath(quiz.id)}>{quiz.name}</Link>
        <small>{[t.learning.tests.questions(quiz.items), t.creator.languages[quiz.language], f.moment(quiz.created_at)].join(', ')}</small>
      </div>
      <Results quiz={quiz} />
    </li>
  )
}

/** Tests that a model writes now, and those that it could not write. */
function Composing() {
  const t = useT()
  const composing = useQuizzing((s) => s.composing)
  if (composing.length === 0) return null
  return (
    <section className={`${css.ongoing} glass`}>
      <h2>{t.learning.tests.writing}</h2>
      <ul>
        {composing.map(({ key, name, error }) => (
          <li key={key} data-failed={error !== null || undefined}>
            <Icon name={error ? 'warning' : 'test'} size={18} />
            <div>
              <strong>{name}</strong>
              {error ? (
                <small role="alert">{errorText(t, error)}</small>
              ) : (
                <span className={strip.strip} aria-hidden="true">
                  <i className={strip.progress} data-unknown />
                </span>
              )}
            </div>
            {error && <IconButton icon="close" label={`${t.shell.close}: ${name}`} onClick={() => dismissQuiz(key)} />}
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Questions that show how well the user, or Argus, knows something. */
export function Tests() {
  const t = useT()
  const { value: all, failed } = quizzes.use()
  const composing = useQuizzing((s) => s.composing.length > 0)
  const [adding, setAdding] = useState(false)
  const possible = sources.use((s) => s.value?.some((source) => source.passages > 0)) ?? false
  const news = useLearning((s) => s.news)
  useEffect(() => {
    if (news.length > 0) seenNews((item) => item.what === 'quiz')
  }, [news])
  if (!all) return failed && <p role="alert">{errorText(t, failed)}</p>
  return (
    <div className={css.main}>
      <Composing />
      <div className={css.bar}>
        <p className={page.muted}>{all.length === 0 && !composing && t.learning.tests.none}</p>
        <Button icon="plus" disabled={!possible} onClick={() => setAdding(true)}>
          {t.learning.tests.add}
        </Button>
      </div>
      {all.length > 0 && (
        <ul>
          {all.map((quiz) => (
            <Row key={quiz.id} quiz={quiz} />
          ))}
        </ul>
      )}
      <NewTestDialog open={adding} onClose={() => setAdding(false)} />
    </div>
  )
}
