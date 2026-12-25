import { api, codeOf, setCreatorToken, type JournalEntry } from '../api/client'
import { loadJournal, replaceEntry } from './journal'
import { resource } from './resource'

/** The assistant's character and rules, and whether this page may change them. */
export const creator = resource(api.creator)

/** When the mode ends by itself, or null while it is off. */
export const useCreatorUntil = () => creator.use((s) => s.value?.until ?? null)

let ending = 0
// The mode ends by itself after a while. Then the page must not go on offering what is refused.
creator.use.subscribe(({ value }) => {
  window.clearTimeout(ending)
  if (value?.until) ending = window.setTimeout(() => void creator.load(), Math.max(0, value.until - Date.now()) + 500)
})

/** Turns Creator Mode on for this page. Throws an ApiError if the passphrase is wrong. */
export async function enterCreatorMode(passphrase: string | null): Promise<void> {
  const { token } = await api.creatorOn(passphrase)
  setCreatorToken(token)
  await Promise.all([creator.load(), loadJournal()])
}

export async function leaveCreatorMode(): Promise<void> {
  await api.creatorOff()
  setCreatorToken(null)
  await Promise.all([creator.load(), loadJournal()])
}

/** Makes a change that needs Creator Mode, and shows what it led to. */
export async function asCreator<T>(change: Promise<T>): Promise<T> {
  try {
    const result = await creator.alter(change)
    await loadJournal()
    return result
  } catch (error) {
    // It may have ended here because it was turned on in another window.
    if (codeOf(error) === 'creator_only') await creator.load()
    throw error
  }
}

export async function takeBack(entry: JournalEntry): Promise<void> {
  replaceEntry(await asCreator(api.undo(entry.id)))
}
