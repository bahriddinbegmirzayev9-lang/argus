import { create } from 'zustand'
import { api, codeOf, type ErrorCode, type NewQuiz, type Quiz } from '../api/client'
import { sources, tell } from './learning'
import { resource } from './resource'
import { noteFailure } from './server'
import { during } from './work'

export const quizzes = resource(api.quizzes)

interface Quizzing {
  /** Tests that a model writes now, and those that it could not write. */
  composing: { key: number; name: string; error: ErrorCode | null }[]
  /** Tests that Argus takes now. */
  examined: string[]
}

export const useQuizzing = create<Quizzing>()(() => ({ composing: [], examined: [] }))

let nextKey = 1

export const dismissQuiz = (key: number) =>
  useQuizzing.setState(({ composing }) => ({ composing: composing.filter((one) => one.key !== key) }))

/** Writing questions takes a model a while, so the user need not wait on the page. Resolves to null if it failed. */
export async function compose(wanted: NewQuiz, name: string): Promise<Quiz | null> {
  const key = nextKey++
  useQuizzing.setState(({ composing }) => ({ composing: [{ key, name, error: null }, ...composing] }))
  try {
    const quiz = await during('thinking', quizzes.alter(api.composeQuiz(wanted)))
    dismissQuiz(key)
    tell({ id: quiz.id, what: 'quiz', name })
    return quiz
  } catch (failure) {
    const error = noteFailure(codeOf(failure))
    useQuizzing.setState(({ composing }) => ({
      // What the user stopped is gone, and nothing went wrong.
      composing: error === 'stopped' ? composing.filter((one) => one.key !== key) : composing.map((one) => (one.key === key ? { ...one, error } : one)),
    }))
    return null
  }
}

/** Argus takes a test. Its answers come one by one, and can be read from the test in the meantime. */
export async function examine(id: string, model: string | null): Promise<Quiz> {
  useQuizzing.setState(({ examined }) => ({ examined: [...examined, id] }))
  try {
    return await during('thinking', quizzes.alter(api.examine(id, model)))
  } finally {
    useQuizzing.setState(({ examined }) => ({ examined: examined.filter((other) => other !== id) }))
    // How well a source is known stands beside it.
    void sources.load()
  }
}
