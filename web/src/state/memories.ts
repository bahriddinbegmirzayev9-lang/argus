import { useEffect } from 'react'
import { api } from '../api/client'
import { resource } from './resource'

/** Everything that is remembered, and how it is used. */
export const memories = resource(api.memories)

const LOOK_AGAIN_MS = 2000

/** The memories, kept up to date for as long as the server is still finding words or contradictions for them. */
export function useMemories() {
  const state = memories.useLoaded()
  const { value } = state
  useEffect(() => {
    if (!value?.working) return
    const id = window.setTimeout(() => void memories.load(), LOOK_AGAIN_MS)
    return () => window.clearTimeout(id)
  }, [value])
  return state
}
