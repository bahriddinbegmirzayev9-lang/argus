import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { Thinking } from '../api/client'
import { PAUSES, type Pause } from '../voice/turns'

export const LANGUAGES = ['en', 'uz', 'ru'] as const
export type Language = (typeof LANGUAGES)[number]

export const QUALITY_CHOICES = ['auto', 'low', 'medium', 'high'] as const
export type QualityChoice = (typeof QUALITY_CHOICES)[number]

export const MOTION_CHOICES = ['system', 'full', 'reduced'] as const
export type MotionChoice = (typeof MOTION_CHOICES)[number]

export const TEXT_SIZES = [90, 100, 112, 125] as const
export type TextSize = (typeof TEXT_SIZES)[number]

/** How fast recordings are played. */
export const SPEEDS = [0.75, 1, 1.25, 1.5, 1.75, 2] as const

export const THINKING_LEVELS = ['off', 'on', 'low', 'high', 'max'] as const satisfies readonly Thinking[]

export interface SettingsValues {
  language: Language
  quality: QualityChoice
  motion: MotionChoice
  textSize: TextSize
  highContrast: boolean
  railExpanded: boolean
  micDeviceId: string | null
  /** The model that answers. Null leaves the choice to the server. */
  model: string | null
  /** How much it reasons before answering. Null is the model's own usual amount. */
  thinking: Thinking | null
  /** Whether a model picks out what is worth learning from something new. As chosen the last time. */
  study: boolean
  /** Whether a model looks at the pictures in it. */
  look: boolean
  /** How fast recordings are played. */
  speed: number
  /** What the user speaks. Null is the language of the interface; with "any", the recogniser finds out. */
  spoken: Language | 'any' | null
  /** Who says something in each language. Null is the best voice there is. */
  voices: Record<Language, string | null>
  voiceSpeed: number
  /** 0 to 1. */
  voiceVolume: number
  /** Whether answers are also said aloud when the user writes. */
  aloud: boolean
  /** Whether the user can interrupt Argus by speaking. */
  interrupting: boolean
  /** Whether in a conversation only that counts which begins with Argus's name. */
  byName: boolean
  /** How long a silence ends a turn. */
  pause: Pause
}

/** How fast Argus speaks. */
export const VOICE_SPEEDS = [0.6, 1.8] as const

/** First match among the browser's languages, else English. */
export function detectLanguage(preferred: readonly string[]): Language {
  for (const tag of preferred) {
    const base = tag.toLowerCase().split('-')[0]
    const match = LANGUAGES.find((l) => l === base)
    if (match) return match
  }
  return 'en'
}

const defaults = (): SettingsValues => ({
  language: detectLanguage(navigator.languages),
  quality: 'auto',
  motion: 'system',
  textSize: 100,
  highContrast: false,
  railExpanded: window.innerWidth >= 1400,
  micDeviceId: null,
  model: null,
  thinking: null,
  study: true,
  look: true,
  speed: 1,
  spoken: null,
  voices: { en: null, uz: null, ru: null },
  voiceSpeed: 1,
  voiceVolume: 1,
  aloud: false,
  interrupting: true,
  byName: false,
  pause: 'usual',
})

const oneOf = <T,>(list: readonly T[], value: unknown, fallback: T): T =>
  list.includes(value as T) ? (value as T) : fallback

const within = (value: unknown, [least, most]: readonly [number, number], fallback: number): number =>
  typeof value === 'number' && value >= least && value <= most ? value : fallback

/** Stored data may be old or hand-edited, so each field is checked on its own. */
export function sanitize(stored: unknown): SettingsValues {
  const d = defaults()
  if (typeof stored !== 'object' || stored === null) return d
  const s = stored as Partial<Record<keyof SettingsValues, unknown>>
  return {
    language: oneOf(LANGUAGES, s.language, d.language),
    quality: oneOf(QUALITY_CHOICES, s.quality, d.quality),
    motion: oneOf(MOTION_CHOICES, s.motion, d.motion),
    textSize: oneOf(TEXT_SIZES, s.textSize, d.textSize),
    highContrast: typeof s.highContrast === 'boolean' ? s.highContrast : d.highContrast,
    railExpanded: typeof s.railExpanded === 'boolean' ? s.railExpanded : d.railExpanded,
    micDeviceId: typeof s.micDeviceId === 'string' ? s.micDeviceId : null,
    model: typeof s.model === 'string' ? s.model : null,
    thinking: oneOf<Thinking | null>(THINKING_LEVELS, s.thinking, null),
    study: typeof s.study === 'boolean' ? s.study : d.study,
    look: typeof s.look === 'boolean' ? s.look : d.look,
    speed: oneOf<number>(SPEEDS, s.speed, d.speed),
    spoken: oneOf<Language | 'any' | null>([...LANGUAGES, 'any'], s.spoken, null),
    voices: Object.fromEntries(
      LANGUAGES.map((language) => {
        const voice = (s.voices as Partial<Record<Language, unknown>> | null | undefined)?.[language]
        return [language, typeof voice === 'string' ? voice : null]
      }),
    ) as Record<Language, string | null>,
    voiceSpeed: within(s.voiceSpeed, VOICE_SPEEDS, d.voiceSpeed),
    voiceVolume: within(s.voiceVolume, [0, 1], d.voiceVolume),
    aloud: typeof s.aloud === 'boolean' ? s.aloud : d.aloud,
    interrupting: typeof s.interrupting === 'boolean' ? s.interrupting : d.interrupting,
    byName: typeof s.byName === 'boolean' ? s.byName : d.byName,
    pause: oneOf(Object.keys(PAUSES) as Pause[], s.pause, d.pause),
  }
}

interface SettingsStore extends SettingsValues {
  update: (values: Partial<SettingsValues>) => void
  reset: () => void
}

export const useSettings = create<SettingsStore>()(
  persist(
    (set) => ({
      ...defaults(),
      update: (values) => set(values),
      reset: () => set(defaults()),
    }),
    {
      name: 'zehn.settings',
      version: 1,
      merge: (stored, current) => ({ ...current, ...sanitize(stored) }),
    },
  ),
)
