import { useEffect } from 'react'
import { api, type Abilities } from '../api/client'
import { resource } from './resource'

/** What this computer has for learning from different kinds of sources. */
export const abilities = resource(api.abilities)

const POLL_MS = 1500

/** Whether something in it changes by itself: a model that is being fetched, or passages that are being prepared. */
const isMoving = ({ installation, meaning, meant, passages }: Abilities) =>
  (installation !== null && installation.error === null) || (meaning?.installed === true && meant < passages)

/** Reads it now, and again and again as long as something in it changes. */
export function useAbilities() {
  const state = abilities.use()
  const moving = state.value !== null && isMoving(state.value)
  useEffect(() => void abilities.load(), [])
  useEffect(() => {
    if (!moving) return
    const timer = window.setInterval(() => void abilities.load(), POLL_MS)
    return () => window.clearInterval(timer)
  }, [moving])
  return state
}
