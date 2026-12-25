import { create } from 'zustand'
import { api, ApiError, codeOf, type ErrorCode, type ReadingWishes, type Source } from '../api/client'
import { sources, watchWork } from './learning'
import { noteFailure } from './server'

/** One thing that the user brings. */
export type Lesson = { file: File } | { address: string } | { name: string; text: string }

export interface Arriving {
  key: number
  name: string
  /** Null while it is on its way to the server. */
  error: ErrorCode | null
  /** For something that is there already: which source it is. */
  detail: string
}

interface Teaching {
  /** What has not been accepted yet, and what was refused. */
  arriving: Arriving[]
  /** What stands in the field, so that a long explanation survives a look at another page. */
  text: string
  /** What the user brought last, and has to decide about: how is it to be learned? */
  brought: readonly Lesson[]
  /** Runs once that is decided. */
  accepted: (() => void) | null
}

export const useTeaching = create<Teaching>()(() => ({ arriving: [], text: '', brought: [], accepted: null }))

/** Asks how something new is to be learned. The Learning Center shows the question. */
export const bring = (brought: readonly Lesson[], accepted: (() => void) | null = null) =>
  useTeaching.setState({ brought, accepted })

let nextKey = 1

export const dismiss = (key: number) =>
  useTeaching.setState(({ arriving }) => ({ arriving: arriving.filter((one) => one.key !== key) }))

const nameOf = (lesson: Lesson) => ('file' in lesson ? lesson.file.name : 'address' in lesson ? lesson.address : lesson.name)

function send(lesson: Lesson, wishes: ReadingWishes): Promise<Source> {
  if ('file' in lesson) return api.addSourceFile(lesson.file, wishes)
  if ('address' in lesson) return api.addSourceLink(lesson.address, wishes)
  return api.addSourceText(lesson.name, lesson.text, wishes)
}

/** Hands everything over, one after the other. Reading goes on at the server, without this page. */
export async function teach(lessons: readonly Lesson[], wishes: ReadingWishes): Promise<void> {
  const queue = lessons.map((lesson) => ({ lesson, key: nextKey++ }))
  useTeaching.setState(({ arriving }) => ({
    arriving: [...arriving, ...queue.map(({ lesson, key }) => ({ key, name: nameOf(lesson), error: null, detail: '' }))],
  }))
  for (const { lesson, key } of queue) {
    try {
      await sources.alter(send(lesson, wishes))
      dismiss(key)
      void watchWork()
    } catch (failure) {
      const error = noteFailure(codeOf(failure))
      const detail = failure instanceof ApiError ? failure.detail : ''
      useTeaching.setState(({ arriving }) => ({
        arriving: arriving.map((one) => (one.key === key ? { ...one, error, detail } : one)),
      }))
    }
  }
}
