import { useEffect } from 'react'
import { create } from 'zustand'
import { codeOf, type ErrorCode } from '../api/client'
import { noteFailure, useServer } from './server'

/** Something that the server keeps and that is shown as a whole. */
export function resource<T>(read: () => Promise<T>) {
  /** `at` is when the value was read. */
  const use = create<{ value: T | null; at: number; failed: ErrorCode | null }>()(() => ({ value: null, at: 0, failed: null }))
  /** Raised with every request, so a slow answer to an old one is ignored. */
  let asked = 0

  async function load(): Promise<void> {
    const mine = ++asked
    try {
      const value = await read()
      if (mine === asked) use.setState({ value, at: Date.now(), failed: null })
    } catch (error) {
      if (mine === asked) use.setState({ failed: noteFailure(codeOf(error)) })
    }
  }

  /** Shows what a change led to. Throws an ApiError if it was not accepted. */
  async function alter<R>(change: Promise<R>): Promise<R> {
    const result = await change
    await load()
    return result
  }

  /** Loads it now, and again when the server is back. */
  function useLoaded() {
    const online = useServer((s) => s.online)
    useEffect(() => {
      if (online !== false) void load()
    }, [online])
    return use()
  }

  return { use, load, alter, useLoaded }
}
