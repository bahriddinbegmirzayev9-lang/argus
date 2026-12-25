import type { ErrorCode } from '../api/client'
import { hasExtras } from '../app/extras'
import type { DetailCode } from '../state/assistant'
import { useSettings, type Language } from '../state/settings'
import en, { type Dictionary } from './en'
import ru from './ru'
import uz from './uz'
import { reworded, WITHOUT } from './without'

export const DICTIONARIES: Record<Language, Dictionary> = { en, uz, ru }
export type { Dictionary }

/** Without the extras, some sentences would speak of sections that are not there. */
const PLAINER = Object.fromEntries(
  Object.entries(WITHOUT).map(([language, words]) => [language, reworded(DICTIONARIES[language as Language], words)]),
) as Record<Language, Dictionary>

export const useT = (): Dictionary => (hasExtras() ? DICTIONARIES : PLAINER)[useSettings((s) => s.language)]

/** Why something failed and what to do about it. */
export const errorText = (t: Dictionary, code: ErrorCode): string => t.errors[code] ?? t.errors.internal

export const detailText = (t: Dictionary, code: DetailCode): string =>
  code in t.details ? t.details[code as keyof Dictionary['details']] : errorText(t, code as ErrorCode)
