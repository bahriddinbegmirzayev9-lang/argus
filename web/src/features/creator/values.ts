import type { PlannedChange } from '../../api/client'
import type { Dictionary } from '../../i18n'
import type { Formats } from '../../i18n/formats'
import { KINDS } from '../../state/permissions'

type Field = keyof Dictionary['creator']['fields']

const isField = (name: string, t: Dictionary): name is Field => name in t.creator.fields

/** What a change was about. Besides settings that can be a tool, or what became of a file. Null if it has no name. */
export function fieldName(t: Dictionary, name: string): string | null {
  if (isField(name, t)) return t.creator.fields[name]
  const kind = KINDS.find((one) => name === `always_${one}`)
  if (kind) return t.security.always.kinds[kind].name
  const others: Partial<Record<string, string>> = { ...t.steps.names, ...t.steps.change }
  return others[name] ?? null
}

const FOREVER = ['lifetime_days', 'expires_at']

/** Settings travel as plain words, such as "warm" or "true". This is what they are called on screen. */
export function valueText(t: Dictionary, f: Formats, field: string, value: string | null): string {
  if (value === null || value === '') return FOREVER.includes(field) ? t.memory.lifetimes.forever : t.creator.nothing
  if (field === 'expires_at') return f.day(Number(value), t)
  if (field === 'size') return f.size(Number(value))
  const names: Partial<Record<string, Record<string, string>>> = {
    tone: t.creator.tones,
    length: t.creator.lengths,
    language: t.creator.languages,
    manner: t.creator.manners,
    learn: t.memory.learns,
    category: t.memory.categories,
    importance: t.memory.importances,
    kind: { ...t.learning.noteKinds, ...t.proposals.kindNames },
    keep: { a: t.creator.oneOfThem, b: t.creator.oneOfThem, both: t.learning.both },
    status: { draft: t.learning.waiting, active: t.creator.yes, approved: t.creator.yes, paused: t.creator.no },
    autonomy: t.security.levels,
    access: t.security.accesses,
    reason: t.approval.reasons,
    decision: { once: t.approval.once, task: t.approval.task, no: t.approval.no },
    ...Object.fromEntries(Object.keys(t.steps.names).map((tool) => [tool, t.security.settings])),
    ...Object.fromEntries(KINDS.map((kind) => [`always_${kind}`, t.security.settings])),
    lifetime_days: Object.fromEntries([30, 90, 365].map((n) => [n, t.memory.lifetimes[`days${n as 30 | 90 | 365}`]])),
  }
  const switched = { true: t.creator.yes, on: t.creator.yes, false: t.creator.no, off: t.creator.no }
  return names[field]?.[value] ?? (value in switched && !names[field] ? switched[value as keyof typeof switched] : value)
}

/** The setting that a planned change is about. Other changes carry words of their own. */
export const FIELD_OF: Partial<Record<PlannedChange['kind'], Field>> = {
  set_tone: 'tone',
  set_length: 'length',
  set_language: 'language',
  set_address: 'address',
  set_manner: 'manner',
  set_instructions: 'instructions',
  set_learning: 'learn',
  set_memory_use: 'use',
}
