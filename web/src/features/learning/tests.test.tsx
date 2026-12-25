import { act, screen, waitFor, within } from '@testing-library/react'
import type { Quiz, QuizAnswer } from '../../api/client'
import en from '../../i18n/en'
import { failure, json, learnedOf, MODELS, question, quizOf, sourceOf } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })
const words = en.learning.tests

const BOOK = sourceOf('Fizika.pdf', { id: 'book' })
const PRIVATE = sourceOf('Kundalik', { id: 'diary', kind: 'explanation', local_only: true })
const EMPTY = sourceOf('Boʻsh', { id: 'empty', passages: 0 })
const library = { 'GET sources': () => json([BOOK, PRIVATE, EMPTY]), 'GET learned': () => json(learnedOf([{ id: 'heat', name: 'Issiqlik', source_ids: ['book'] }])) }

const answered = (item_id: string, values: Partial<QuizAnswer>): QuizAnswer => ({ item_id, answer: '', verdict: 'wrong', remark: '', met: [], found: null, ...values })

describe('writing a test', () => {
  it('goes on in the background, and the test then stands in the list', async () => {
    let done!: (response: Response) => void
    const quiz = quizOf('Fizika.pdf', [], { id: 'quiz', source_id: 'book', items: 10 })
    let kept: Quiz[] = []
    const { user, server } = openApp('/learning/tests', {
      ...library,
      'GET quizzes': () => json(kept),
      'POST quizzes': () => new Promise<Response>((resolve) => (done = resolve)),
    })
    expect(await screen.findByText(words.none)).toBeInTheDocument()
    await waitFor(() => expect(button(words.add)).toBeEnabled())
    await user.click(button(words.add))
    const dialog = screen.getByRole('dialog', { name: words.title })
    const about = within(dialog).getByRole('combobox', { name: words.about })
    // Nothing can be asked about what has no text.
    expect(within(about).getAllByRole('option').map((one) => one.textContent)).toEqual(['Fizika.pdf', 'Kundalik', 'Issiqlik'])
    await user.click(within(dialog).getByRole('radio', { name: '10' }))
    await user.click(within(dialog).getByRole('checkbox', { name: words.kinds.choice }))
    await user.click(within(dialog).getByRole('checkbox', { name: words.kinds.exercise }))
    await user.selectOptions(within(dialog).getByRole('combobox', { name: words.language }), 'Русский')
    expect(dialog).toHaveTextContent(words.writer(en.learning.someLocal))
    await user.click(within(dialog).getByRole('button', { name: words.write }))

    const writing = (await screen.findByRole('heading', { name: words.writing })).closest('section')!
    expect(writing).toHaveTextContent('Fizika.pdf')
    expect(server.calls.find((call) => call.method === 'POST')).toMatchObject({
      path: 'quizzes',
      body: { source_id: 'book', topic_id: null, count: 10, kinds: ['short', 'exercise'], language: 'ru', model: 'fake/small' },
    })
    kept = [quiz]
    await act(async () => done(json(quiz, 201)))
    const link = await screen.findByRole('link', { name: 'Fizika.pdf' })
    expect(link).toHaveAttribute('href', '/learning/tests/quiz')
    expect(link.closest('li')).toHaveTextContent(`${words.questions(10)}, Oʻzbekcha`)
    expect(writing).not.toBeInTheDocument()
  })

  it('needs at least one kind of question, and says who writes', async () => {
    const { user } = openApp('/learning/tests', library)
    await waitFor(() => expect(button(words.add)).toBeEnabled())
    await user.click(button(words.add))
    await user.click(screen.getByRole('checkbox', { name: words.kinds.choice }))
    await user.click(screen.getByRole('checkbox', { name: words.kinds.short }))
    expect(button(words.write)).toBeDisabled()
  })

  it('says so if it did not work', async () => {
    const { user } = openApp('/learning/tests', { ...library, 'POST quizzes': () => failure('bad_output', 503) })
    await waitFor(() => expect(button(words.add)).toBeEnabled())
    await user.click(button(words.add))
    await user.click(button(words.write))
    const writing = (await screen.findByRole('alert')).closest('section')!
    expect(writing).toHaveTextContent(en.errors.bad_output)
    await user.click(within(writing).getByRole('button', { name: /Fizika\.pdf/ }))
    expect(writing).not.toBeInTheDocument()
  })
})

describe('taking a test', () => {
  const CHOICE = question('Suv necha gradusda qaynaydi?', { id: 'q1' })
  const SHORT = question('Muz nima uchun suzadi?', { id: 'q2', kind: 'short', options: [] })
  const EXERCISE = question('Quvvatni hisoblang.', { id: 'q3', kind: 'exercise', options: [] })
  /** What the server shows once the user has answered. */
  const SOLVED = {
    q1: { answer: '100', quote: 'Suv **100** gradusda qaynaydi.', source_id: 'book', passage_id: 7, place: { page: 3, heading: null, path: null, line: null, start_ms: null, end_ms: null } },
    q2: { answer: 'U suvdan yengil.', quote: 'Muz suvdan yengil.', source_id: 'book' },
    q3: { answer: 'P = 220 · 2 = 440 W', criteria: ['Formula', 'Birlik'] },
  }
  const JUDGED: Record<string, Partial<QuizAnswer>> = {
    q1: { verdict: 'wrong' },
    q2: { verdict: 'partly', remark: 'Zichlik aytilmagan.' },
    q3: { verdict: 'right', met: [true, false] },
  }

  /** A test at the server, which keeps the answers. */
  async function openTest(values: Partial<Quiz> = {}, handlers: Parameters<typeof openApp>[1] = {}) {
    let quiz = quizOf('Fizika.pdf', [CHOICE, SHORT, EXERCISE], { id: 'quiz', source_id: 'book', ...values })
    const app = openApp('/learning/tests/quiz', {
      ...library,
      'GET quizzes': () => json([quiz]),
      'GET quizzes/quiz': () => json(quiz),
      'POST quizzes/quiz/answers': ({ body }) => {
        const { item_id, answer } = body as { item_id: 'q1' | 'q2' | 'q3'; answer: string }
        const given = answered(item_id, answer ? { answer, ...JUDGED[item_id] } : {})
        const answers = [...(quiz.attempts[0]?.answers ?? []), given]
        const finished = answers.length === quiz.questions.length
        const solved = quiz.questions.map((one) => (one.id === item_id ? { ...one, ...SOLVED[item_id] } : one))
        quiz = {
          ...quiz, questions: solved, user: finished ? { right: 1, asked: 3, at: 2_000 } : null,
          attempts: [{ id: 'a', taker: 'user', model: null, started_at: 1_000, finished_at: finished ? 2_000 : null, answers }],
        }
        return json({ answer: given, question: solved.find((one) => one.id === item_id), finished })
      },
      'POST quizzes/quiz/again': () => json((quiz = quizOf('Fizika.pdf', [CHOICE, SHORT, EXERCISE], { id: 'quiz', source_id: 'book', user: { right: 1, asked: 3, at: 2_000 } }))),
      ...handlers,
    })
    await screen.findByRole('heading', { level: 1, name: 'Fizika.pdf' })
    const sent = () => app.server.calls.filter((call) => call.method !== 'GET').map(({ method, path, body }) => ({ method, path, body }))
    return { ...app, sent, change: (next: Partial<Quiz>) => void (quiz = { ...quiz, ...next }) }
  }
  const asked = (text: string) => screen.findByRole('heading', { level: 2, name: text })

  it('goes question by question, and shows what the source says only after the answer', async () => {
    const { user, sent } = await openTest()
    await asked(CHOICE.question)
    expect(screen.getByText(words.question(1, 3))).toBeInTheDocument()
    expect(screen.queryByText(words.bySource)).not.toBeInTheDocument()
    // The next questions cannot be looked at yet.
    expect(button(words.question(2, 3))).toBeDisabled()
    await user.click(button('90'))
    await screen.findByText(words.bySource)
    expect(button(/^90/)).toHaveTextContent(words.yourAnswer)
    expect(button(/^100/)).toHaveTextContent(words.rightAnswer)
    expect(button(/^100/)).toBeDisabled()
    expect(screen.getByText('Suv 100 gradusda qaynaydi.').tagName).toBe('Q')
    expect(screen.getByRole('link', { name: 'Fizika.pdf' })).toHaveAttribute('href', '/learning/sources/book?p=7')

    await user.click(button(words.next))
    await waitFor(async () => expect(await asked(SHORT.question)).toHaveFocus())
    expect(screen.getByText(words.judged(en.learning.someLocal))).toBeInTheDocument()
    expect(button(words.answer)).toBeDisabled()
    await user.type(screen.getByRole('textbox', { name: words.yourAnswer }), 'U yengil.{Enter}')
    await screen.findByText('Zichlik aytilmagan.')
    expect(screen.getByText('Zichlik aytilmagan.').closest('[role=status]')).toHaveTextContent(`${words.yourAnswer}U yengil.${words.verdicts.partly}`)
    expect(screen.getByText('U suvdan yengil.')).toBeInTheDocument()

    await user.click(button(words.next))
    // The focus follows a moment later. What is typed before that would not reach the box.
    await waitFor(async () => expect(await asked(EXERCISE.question)).toHaveFocus())
    await user.type(screen.getByRole('textbox', { name: words.yourAnswer }), 'P = 440')
    await user.click(button(words.answer))
    await screen.findByText(words.solution)
    // A model wrote it, and the page says so.
    expect(screen.getByText(words.solutionHint)).toBeInTheDocument()
    expect(screen.getByText('Formula').closest('li')).toHaveAttribute('data-met', 'true')
    expect(screen.getByText('Birlik').closest('li')).not.toHaveAttribute('data-met')

    await user.click(button(words.seeResult))
    await asked(words.finished)
    expect(screen.getByText(words.you, { selector: 'dt' }).parentElement).toHaveTextContent(words.result(1, 3))
    expect(screen.getByText('Argus', { selector: 'dt' }).parentElement).toHaveTextContent(words.untaken)
    // Every question can be looked at again.
    await user.click(button(`${words.question(2, 3)}: ${words.verdicts.partly}`))
    await asked(SHORT.question)
    expect(sent().map(({ body }) => body)).toEqual([
      { item_id: 'q1', answer: '90', model: 'fake/small' },
      { item_id: 'q2', answer: 'U yengil.', model: 'fake/small' },
      { item_id: 'q3', answer: 'P = 440', model: 'fake/small' },
    ])
  })

  it('accepts that something is not known, and can be taken again', async () => {
    const { user, sent } = await openTest()
    for (const text of [CHOICE.question, SHORT.question, EXERCISE.question]) {
      await asked(text)
      await user.click(button(words.skip))
      await user.click(await screen.findByRole('button', { name: text === EXERCISE.question ? words.seeResult : words.next }))
    }
    await asked(words.finished)
    expect(sent().map(({ body }) => (body as QuizAnswer).answer)).toEqual(['', '', ''])
    await user.click(button(words.again))
    await asked(CHOICE.question)
    expect(sent().at(-1)).toMatchObject({ path: 'quizzes/quiz/again' })
    expect(screen.queryByText(words.bySource)).not.toBeInTheDocument()
  })

  it('keeps the answer if it could not be judged', async () => {
    const { user } = await openTest({ questions: [SHORT] }, { 'POST quizzes/quiz/answers': () => failure('unreachable', 503) })
    await asked(SHORT.question)
    await user.type(screen.getByRole('textbox', { name: words.yourAnswer }), 'U yengil.')
    await user.click(button(words.answer))
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.unreachable)
    expect(screen.getByRole('textbox', { name: words.yourAnswer })).toHaveValue('U yengil.')
    expect(button(words.answer)).toBeEnabled()
  })

  it('has Argus take it too, one answer after the other', async () => {
    let done!: (response: Response) => void
    const attempt = { id: 'z', taker: 'zehn' as const, model: 'Small', started_at: 1_000, finished_at: null }
    const first = answered('q1', { answer: '100', verdict: 'right', found: true })
    const { user, sent, change } = await openTest({}, { 'POST quizzes/quiz/take': () => new Promise<Response>((resolve) => (done = resolve)) })
    expect(screen.getByText(words.zehnHint(en.learning.someLocal))).toBeInTheDocument()
    await user.click(button(words.zehnTakes))
    expect(await screen.findByText(words.zehnRunning(0, 3))).toBeInTheDocument()
    change({ attempts: [{ ...attempt, answers: [first] }] })
    expect(await screen.findByText(words.zehnRunning(1, 3), undefined, { timeout: 3000 })).toBeInTheDocument()
    const all = [first, answered('q2', { answer: '', found: false }), answered('q3', { answer: 'P = 440 W', verdict: 'partly', remark: 'Hisob yoʻq.', found: true })]
    change({ attempts: [{ ...attempt, finished_at: 2_000, answers: all }], zehn: { right: 1, asked: 3, at: 2_000 } })
    await act(async () => done(json(quizOf('Fizika.pdf', []))))
    await screen.findByRole('button', { name: words.zehnAgain })
    await user.click(button(words.zehnAnswers))
    const list = screen.getByText('P = 440 W').closest('ol')!
    expect(list).toHaveTextContent(words.notFound)
    expect(list).toHaveTextContent('Hisob yoʻq.')
    // What would be right stays hidden, because the user has not answered yet.
    expect(list).not.toHaveTextContent(words.bySource)
    expect(sent()).toEqual([{ method: 'POST', path: 'quizzes/quiz/take', body: { model: 'fake/small' } }])
  })

  it('stays on this computer if the source is private', async () => {
    const { user, sent } = await openTest({ source_id: 'diary' }, { 'GET models': () => json({ ...MODELS, usual: 'fake/seeing' }) })
    await waitFor(() => expect(screen.getByText(words.zehnHint(en.learning.someLocal))).toBeInTheDocument())
    await user.click(button('90'))
    await waitFor(() => expect(sent()[0]?.body).toMatchObject({ model: 'fake/small' }))
  })

  it('is deleted only after asking', async () => {
    const { user, sent, path } = await openTest({}, { 'DELETE quizzes/quiz': () => new Response(null, { status: 204 }) })
    await user.click(button(words.remove))
    const dialog = screen.getByRole('dialog', { name: words.removeTitle })
    expect(sent()).toEqual([])
    await user.click(within(dialog).getByRole('button', { name: words.remove }))
    await waitFor(() => expect(path()).toBe('/learning/tests'))
    expect(sent()).toEqual([{ method: 'DELETE', path: 'quizzes/quiz', body: undefined }])
  })

  it('says so if there is no such test', async () => {
    openApp('/learning/tests/nothing', { ...library, 'GET quizzes/nothing': () => failure('not_found', 404) })
    expect(await screen.findByRole('heading', { level: 1, name: en.errors.not_found })).toBeInTheDocument()
  })
})
