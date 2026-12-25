import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'
import { api, codeOf, type Attachment, type ErrorCode } from '../api/client'
import { noteFailure } from '../state/server'

export const MOST_FILES = 10
export const LONGEST_TEXT = 200_000
const LARGEST_FILE = 32 * 1024 * 1024

export interface DraftFile {
  key: string
  name: string
  /** Null while the server reads the file, or if it could not. */
  attachment: Attachment | null
  error: ErrorCode | null
}

export interface Draft {
  text: string
  files: DraftFile[]
  /** A new conversation that neither uses nor adds to the memory. */
  withoutMemory?: boolean
}

const EMPTY: Draft = { text: '', files: [] }

/** Where a new conversation is being written. */
export const NEW = 'new'

/** What the user has typed but not sent, for each conversation. It survives moving around and reloading. */
export const useDrafts = create<{ drafts: Record<string, Draft> }>()(
  persist(() => ({ drafts: {} }), {
    name: 'zehn.drafts',
    storage: createJSONStorage(() => sessionStorage),
    // Files that were still being read are lost with the page that sent them.
    partialize: ({ drafts }) => ({
      drafts: Object.fromEntries(
        Object.entries<Draft>(drafts).map(([place, d]) => [place, { ...d, files: d.files.filter((f) => f.attachment) }]),
      ),
    }),
  }),
)

export const draftOf = (place: string): Draft => useDrafts.getState().drafts[place] ?? EMPTY
export const useDraft = (place: string): Draft => useDrafts((s) => s.drafts[place] ?? EMPTY)

function change(place: string, wanted: (draft: Draft) => Partial<Draft>) {
  useDrafts.setState(({ drafts }) => {
    const draft = drafts[place] ?? EMPTY
    const next = { ...draft, ...wanted(draft) }
    const others = Object.entries(drafts).filter(([name]) => name !== place)
    if (next.text || next.files.length || next.withoutMemory) others.push([place, next])
    return { drafts: Object.fromEntries(others) }
  })
}

export const writeDraft = (place: string, text: string) => change(place, () => ({ text }))
export const setWithoutMemory = (place: string, withoutMemory: boolean) => change(place, () => ({ withoutMemory }))

export const clearDraft = (place: string) =>
  useDrafts.setState(({ drafts }) => ({
    drafts: Object.fromEntries(Object.entries(drafts).filter(([name]) => name !== place)),
  }))

const reading = new Map<string, AbortController>()
let nextKey = 1

/** Attaches files and has them read. Returns how many did not fit any more. */
export function addFiles(place: string, files: readonly File[]): number {
  const room = Math.max(0, MOST_FILES - draftOf(place).files.length)
  for (const file of files.slice(0, room)) void addFile(place, file)
  return Math.max(0, files.length - room)
}

async function addFile(place: string, file: File) {
  const key = `${Date.now().toString(36)}-${nextKey++}`
  const update = (values: Partial<DraftFile>) =>
    change(place, ({ files }) => ({ files: files.map((f) => (f.key === key ? { ...f, ...values } : f)) }))
  const tooLarge = file.size > LARGEST_FILE
  change(place, ({ files }) => ({
    files: [...files, { key, name: file.name, attachment: null, error: tooLarge ? 'file_too_large' : null }],
  }))
  if (tooLarge) return
  const cancel = new AbortController()
  reading.set(key, cancel)
  try {
    const attachment = await api.addFile(file, cancel.signal)
    // Taken out again while it was being read: the server must not keep it.
    if (cancel.signal.aborted) void api.removeFile(attachment.id).catch(() => undefined)
    else update({ attachment })
  } catch (error) {
    if (!cancel.signal.aborted) update({ error: noteFailure(codeOf(error)) })
  } finally {
    reading.delete(key)
  }
}

export function removeFile(place: string, file: DraftFile) {
  reading.get(file.key)?.abort()
  change(place, ({ files }) => ({ files: files.filter((f) => f.key !== file.key) }))
  if (file.attachment) void api.removeFile(file.attachment.id).catch(() => undefined)
}
