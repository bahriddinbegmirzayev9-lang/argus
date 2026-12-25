import { useCallback, useEffect, useId, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, codeOf, type ErrorCode, type Quiz, type QuizAnswer, type QuizItem, type Verdict } from '../../api/client'
import { PRODUCT } from '../../app/product'
import { Confirm } from '../../design/Confirm'
import { Button, IconButton, TextBox } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { sources } from '../../state/learning'
import { examine, quizzes, useQuizzing } from '../../state/quizzes'
import { noteFailure } from '../../state/server'
import { useAct } from '../../state/useAct'
import { during } from '../../state/work'
import page from '../page.module.css'
import { placeOf, sourcePath, TESTS } from './places'
import { bare } from './Prose'
import source from './Source.module.css'
import { useWorker } from './Steps'
import css from './Tests.module.css'

const LONGEST_ANSWER = 20_000
const POLL_MS = 1500

type Taker = 'user' | 'zehn'

const answersOf = (quiz: Quiz, taker: Taker): ReadonlyMap<string, QuizAnswer> =>
  new Map(quiz.attempts.find((attempt) => attempt.taker === taker)?.answers.map((answer) => [answer.item_id, answer]))

/** One segment for each question: solid for right, half for partly, hollow for wrong. */
function Strip({ quiz, answers, now, onGo }: { quiz: Quiz; answers: ReadonlyMap<string, QuizAnswer>; now: string | null; onGo: (id: string) => void }) {
  const t = useT()
  return (
    <ol className={css.strip}>
      {quiz.questions.map(({ id }, i) => {
        const verdict = answers.get(id)?.verdict
        const name = t.learning.tests.question(i + 1, quiz.questions.length)
        return (
          <li key={id}>
            <button
              type="button"
              data-verdict={verdict}
              aria-current={id === now ? 'step' : undefined}
              aria-label={verdict ? `${name}: ${t.learning.tests.verdicts[verdict]}` : name}
              title={verdict ? t.learning.tests.verdicts[verdict] : undefined}
              disabled={!verdict && id !== now}
              onClick={() => onGo(id)}
            />
          </li>
        )
      })}
    </ol>
  )
}

const Mark = ({ verdict }: { verdict: Verdict }) => {
  const t = useT()
  return (
    <strong className={css.verdict} data-verdict={verdict}>
      <i aria-hidden="true" />
      {t.learning.tests.verdicts[verdict]}
    </strong>
  )
}

/** The words of the source that a question was made from. */
function Rests({ item: { source_id, quote, place, passage_id } }: { item: QuizItem }) {
  const t = useT()
  const name = sources.use((s) => s.value?.find((one) => one.id === source_id)?.name)
  if (!quote) return null
  return (
    <div>
      <h4>{t.learning.tests.bySource}</h4>
      <q>{bare(quote)}</q>
      {source_id && name && (
        <small>
          <Link to={sourcePath(source_id, { p: passage_id })}>{name}</Link> {place && placeOf(t, place)}
        </small>
      )}
    </div>
  )
}

/** What was answered, and what would have been right. */
function Solution({ item, answer }: { item: QuizItem; answer: QuizAnswer }) {
  const t = useT()
  const exercise = item.kind === 'exercise'
  return (
    <div className={css.solution}>
      {item.kind !== 'choice' && (
        <div>
          <h4>{t.learning.tests.yourAnswer}</h4>
          <p>{answer.answer || t.learning.tests.unanswered}</p>
        </div>
      )}
      <div>
        <Mark verdict={answer.verdict} />
        {answer.remark && <p>{answer.remark}</p>}
      </div>
      {item.criteria && item.criteria.length > 0 && (
        <div>
          <h4>{t.learning.tests.contains}</h4>
          <ul className={css.criteria}>
            {item.criteria.map((criterion, i) => (
              <li key={criterion} data-met={answer.met[i] || undefined}>
                <Icon name={answer.met[i] ? 'check' : 'close'} size={16} />
                {criterion}
              </li>
            ))}
          </ul>
        </div>
      )}
      {item.answer && (exercise || answer.verdict !== 'right') && item.kind !== 'choice' && (
        <div>
          <h4>{exercise ? t.learning.tests.solution : t.learning.tests.rightAnswer}</h4>
          <p>{item.answer}</p>
          {exercise && <small>{t.learning.tests.solutionHint}</small>}
        </div>
      )}
      <Rests item={item} />
    </div>
  )
}

/** The possible answers. Once one was chosen, they show which is right. */
function Options({
  item,
  answer,
  busy,
  onChoose,
}: {
  item: QuizItem
  answer: QuizAnswer | undefined
  busy: boolean
  onChoose: (option: string) => void
}) {
  const t = useT()
  return (
    <ul className={css.options}>
      {item.options.map((option) => {
        const right = option === item.answer
        const mine = option === answer?.answer
        const state = answer ? (right ? 'right' : mine ? 'wrong' : 'other') : undefined
        return (
          <li key={option}>
            <button type="button" disabled={busy || answer !== undefined} data-state={state} onClick={() => onChoose(option)}>
              <i aria-hidden="true" />
              <span>
                {option}
                {state === 'right' && <small>{t.learning.tests.rightAnswer}</small>}
                {mine && !right && <small>{t.learning.tests.yourAnswer}</small>}
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}

function Question({
  item,
  number,
  all,
  answer,
  judge,
  onAnswer,
  next,
}: {
  item: QuizItem
  number: number
  all: number
  answer: QuizAnswer | undefined
  /** Who decides about answers in the user's own words. */
  judge: string
  onAnswer: (answer: string) => Promise<unknown>
  next: { label: string; run: () => void } | null
}) {
  const t = useT()
  const id = useId()
  const [text, setText] = useState('')
  const { busy, failed, act } = useAct()
  const give = (words: string) => void act(() => onAnswer(words))
  const skip = (
    <Button quiet disabled={busy} onClick={() => give('')}>
      {t.learning.tests.skip}
    </Button>
  )
  return (
    <section className={css.question} aria-labelledby={id}>
      <small>{t.learning.tests.question(number, all)}</small>
      <h2 id={id} tabIndex={-1} data-question>
        {item.question}
      </h2>
      {item.kind === 'choice' && <Options item={item} answer={answer} busy={busy} onChoose={give} />}
      {item.kind === 'choice' && !answer && skip}
      {item.kind !== 'choice' && !answer && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (text.trim() && !busy) give(text.trim())
          }}
        >
          <TextBox
            sentence={item.kind === 'short'}
            rows={item.kind === 'exercise' ? 6 : 2}
            aria-label={t.learning.tests.yourAnswer}
            placeholder={t.learning.tests.yourAnswer}
            maxLength={LONGEST_ANSWER}
            disabled={busy}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <p className={page.muted}>{t.learning.tests.judged(judge)}</p>
          <div>
            <Button type="submit" disabled={busy || !text.trim()}>
              {t.learning.tests.answer}
            </Button>
            {skip}
          </div>
        </form>
      )}
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <div role="status">{answer && <Solution item={item} answer={answer} />}</div>
      {answer && next && (
        <Button data-next icon="enter" onClick={next.run}>
          {next.label}
        </Button>
      )}
    </section>
  )
}

/** What Argus answered. The right answers stay hidden for questions that the user has not answered yet. */
function ArgusAnswers({ quiz }: { quiz: Quiz }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  const answers = answersOf(quiz, 'zehn')
  if (answers.size === 0) return null
  return (
    <div className={css.zehn}>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="chevron" size={14} />
        {t.learning.tests.zehnAnswers}
      </button>
      {open && (
        <ol>
          {quiz.questions.map((item) => {
            const answer = answers.get(item.id)
            return (
              answer && (
                <li key={item.id}>
                  <strong>{item.question}</strong>
                  <p>{answer.answer || t.learning.tests.unanswered}</p>
                  <Mark verdict={answer.verdict} />
                  {answer.remark && <p>{answer.remark}</p>}
                  {answer.found === false && <small>{t.learning.tests.notFound}</small>}
                </li>
              )
            )
          })}
        </ol>
      )}
    </div>
  )
}

/** How both did, question by question. */
function Score({ quiz }: { quiz: Quiz }) {
  const t = useT()
  return (
    <dl className={css.score}>
      {(['user', 'zehn'] as const).map((taker) => {
        const result = quiz[taker]
        const answers = answersOf(quiz, taker)
        return (
          <div key={taker} data-taken={result !== null || undefined}>
            <dt>{taker === 'user' ? t.learning.tests.you : PRODUCT.name}</dt>
            <dd aria-hidden="true">
              {quiz.questions.map(({ id }) => (
                <i key={id} data-verdict={answers.get(id)?.verdict} />
              ))}
            </dd>
            <dd>{result ? t.learning.tests.result(result.right, result.asked) : t.learning.tests.untaken}</dd>
          </div>
        )
      })}
    </dl>
  )
}

/** Has Argus answer the same questions, as proof of what it knows. */
function Argus({ quiz, localOnly, reload }: { quiz: Quiz; localOnly: boolean; reload: () => Promise<unknown> }) {
  const t = useT()
  const running = useQuizzing((s) => s.examined.includes(quiz.id))
  const worker = useWorker(localOnly)
  const { busy, failed, act } = useAct()
  const attempt = quiz.attempts.find((one) => one.taker === 'zehn')
  useEffect(() => {
    if (!running) return
    const timer = window.setInterval(() => void reload(), POLL_MS)
    return () => window.clearInterval(timer)
  }, [running, reload])
  const take = () =>
    act(async () => {
      await examine(quiz.id, worker?.id ?? null)
      await reload()
    })
  return (
    <section className={css.taker}>
      {running ? (
        <p role="status">{t.learning.tests.zehnRunning(attempt?.finished_at ? 0 : (attempt?.answers.length ?? 0), quiz.questions.length)}</p>
      ) : (
        <>
          <Button disabled={busy || !worker} onClick={() => void take()}>
            {quiz.zehn ? t.learning.tests.zehnAgain : t.learning.tests.zehnTakes}
          </Button>
          {worker && (
            <p className={page.muted}>{t.learning.tests.zehnHint(worker.local ? t.learning.someLocal : worker.label)}</p>
          )}
        </>
      )}
      {failed && failed !== 'stopped' && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <ArgusAnswers quiz={quiz} />
    </section>
  )
}

function Opened({ quiz, setQuiz, reload }: { quiz: Quiz; setQuiz: (quiz: Quiz) => void; reload: () => Promise<unknown> }) {
  const t = useT()
  const navigate = useNavigate()
  const { busy, failed, act } = useAct()
  const [asking, setAsking] = useState(false)
  const answers = answersOf(quiz, 'user')
  const open = quiz.questions.find((question) => !answers.has(question.id))
  /** Null for the result. A question that was just answered stays until the user goes on. */
  const [now, setNow] = useState<string | null>(open?.id ?? null)
  const localOnly = sources.use((s) => s.value?.find((one) => one.id === quiz.source_id)?.local_only) ?? false
  const worker = useWorker(localOnly)
  const index = quiz.questions.findIndex((question) => question.id === now)
  const item = quiz.questions[index]

  const go = (id: string | null) => {
    setNow(id)
    // What was asked before is gone, and with it the button that had the focus.
    requestAnimationFrame(() => document.querySelector<HTMLElement>('[data-question]')?.focus({ preventScroll: true }))
  }
  const answer = async (question: QuizItem, words: string) => {
    const asked = api.answerQuiz(quiz.id, question.id, words, worker?.id ?? null)
    // Choices are compared at the server. Everything else a model reads.
    await (question.kind === 'choice' || !words ? asked : during('thinking', asked))
    await reload()
    void quizzes.load()
  }
  const again = () =>
    act(async () => {
      const fresh = await quizzes.alter(api.quizAgain(quiz.id))
      setQuiz(fresh)
      go(fresh.questions[0]?.id ?? null)
    })
  return (
    <>
      <header className={source.head}>
        <Link to={TESTS} state={{ from: quiz.id }}>
          <Icon name="chevron" size={16} />
          {t.learning.tests.back}
        </Link>
        <div>
          <Icon name="test" size={26} />
          <h1 tabIndex={-1}>{quiz.name}</h1>
          <span />
          <IconButton icon="trash" label={t.learning.tests.remove} onClick={() => setAsking(true)} />
        </div>
      </header>
      <Strip quiz={quiz} answers={answers} now={now} onGo={go} />
      {item ? (
        <Question
          key={item.id}
          item={item}
          number={index + 1}
          all={quiz.questions.length}
          answer={answers.get(item.id)}
          judge={worker && !worker.local ? worker.label : t.learning.someLocal}
          onAnswer={(words) => answer(item, words)}
          next={
            open
              ? { label: t.learning.tests.next, run: () => go(open.id) }
              : { label: t.learning.tests.seeResult, run: () => go(null) }
          }
        />
      ) : (
        <section className={css.finished}>
          <h2 tabIndex={-1} data-question>
            {t.learning.tests.finished}
          </h2>
          <Score quiz={quiz} />
          <div className={page.actions}>
            <Button icon="again" disabled={busy} onClick={() => void again()}>
              {t.learning.tests.again}
            </Button>
          </div>
          {failed && (
            <p role="alert" className={page.failed}>
              {errorText(t, failed)}
            </p>
          )}
        </section>
      )}
      <Argus quiz={quiz} localOnly={localOnly} reload={reload} />
      <Confirm
        open={asking}
        title={t.learning.tests.removeTitle}
        action={t.learning.tests.remove}
        onClose={() => setAsking(false)}
        onConfirm={async () => {
          await api.removeQuiz(quiz.id)
          void navigate(TESTS)
          await quizzes.load()
        }}
      >
        <p>{t.learning.tests.removeText}</p>
        <p>{t.memory.inBackups}</p>
      </Confirm>
    </>
  )
}

/** One test, taken question by question. */
export function TestPage() {
  const t = useT()
  const { id = '' } = useParams()
  const [read, setRead] = useState<{ quiz: Quiz | null; failed: ErrorCode | null }>({ quiz: null, failed: null })
  const setQuiz = useCallback((quiz: Quiz) => setRead({ quiz, failed: null }), [])
  const reload = useCallback(
    async (signal?: AbortSignal) => {
      try {
        setQuiz(await api.quiz(id, signal))
      } catch (error) {
        // What is on screen stays, for example while the server starts again.
        if (!signal?.aborted) setRead(({ quiz }) => ({ quiz, failed: noteFailure(codeOf(error)) }))
      }
    },
    [id, setQuiz],
  )
  useEffect(() => {
    const leaving = new AbortController()
    void reload(leaving.signal)
    return () => leaving.abort()
  }, [reload])
  const again = useCallback(() => reload(), [reload])
  const { quiz, failed } = read
  return (
    <div className={page.scroll} data-scroller>
      <div className={`${page.page} ${css.sheet}`}>
        {quiz?.id === id ? (
          <Opened key={id} quiz={quiz} setQuiz={setQuiz} reload={again} />
        ) : (
          failed && (
            <header className={source.head}>
              <Link to={TESTS}>
                <Icon name="chevron" size={16} />
                {t.learning.tests.back}
              </Link>
              <h1 tabIndex={-1}>{errorText(t, failed)}</h1>
            </header>
          )
        )}
      </div>
    </div>
  )
}
