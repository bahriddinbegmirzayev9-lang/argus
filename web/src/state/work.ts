import { create } from 'zustand'

/** Requests for which the assistant thinks or learns without writing an answer. */
interface Work {
  running: { id: number; state: 'thinking' | 'learning' }[]
}

export const useWork = create<Work>()(() => ({ running: [] }))

let nextId = 1

/** Shows the assistant in this state for as long as the work takes. */
export async function during<T>(state: 'thinking' | 'learning', work: Promise<T>): Promise<T> {
  const id = nextId++
  useWork.setState(({ running }) => ({ running: [...running, { id, state }] }))
  try {
    return await work
  } finally {
    useWork.setState(({ running }) => ({ running: running.filter((other) => other.id !== id) }))
  }
}
