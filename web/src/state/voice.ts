import { create } from 'zustand'
import { api, type VoiceState } from '../api/client'
import { resource } from './resource'

/** What the microphone is for. It is never on without one of these. */
export type VoiceMode =
  | 'off'
  /** What is said is written into the message field. */
  | 'dictate'
  /** What is said is sent, and the answer is said aloud. */
  | 'talk'
  /** Only shows what is understood. */
  | 'try'

interface Voice {
  mode: VoiceMode
  phase: 'opening' | 'waiting' | 'hearing' | 'writing'
  /** The user has turned the microphone off for a while, without ending the conversation. */
  muted: boolean
  /** What was understood last. */
  heard: string | null
  /** How long it took to write it down. */
  took: number | null
  /** Why the last thing that was said did not count. */
  ignored: 'name' | 'nothing' | 'away' | null
}

export const useVoice = create<Voice>()(() => ({ mode: 'off', phase: 'waiting', muted: false, heard: null, took: null, ignored: null }))

/** What Argus is saying: the id of a message, or a name for something else. */
export const useSaying = create<{ about: string | null }>()(() => ({ about: null }))

/** What there is to listen and to speak with. */
export const voices = resource<VoiceState>(() => api.voice())
