import type { SkillInput } from '../../api/client'

/** What a test gives to a program: its inputs, as they stand in JSON. A file has a name and a text. */
export type Given = Record<string, unknown>

/** Null if it is not an object. Then it can only be shown as it is. */
export function readGiven(text: string): Given | null {
  if (!text.trim()) return {}
  try {
    const value: unknown = JSON.parse(text)
    return typeof value === 'object' && value !== null && !Array.isArray(value) ? (value as Given) : null
  } catch {
    return null
  }
}

export interface GivenFile {
  name: string
  text: string
}

export const asFile = (value: unknown): GivenFile => {
  const { name, text } = (typeof value === 'object' && value !== null ? value : {}) as Partial<Record<string, unknown>>
  return { name: typeof name === 'string' ? name : '', text: typeof text === 'string' ? text : '' }
}

/** Only what the program takes, and nothing that was left empty. */
export function writeGiven(given: Given, inputs: readonly SkillInput[]): string {
  const kept = inputs.flatMap(({ name }) => {
    const value = given[name]
    return value === undefined || value === '' ? [] : [[name, value] as const]
  })
  return JSON.stringify(Object.fromEntries(kept))
}

/** A program that is about to be written gets its inputs under the names that stand in its first line. */
export function programFor(inputs: readonly SkillInput[]): string {
  return `def run(${inputs.map(({ name, required }) => (required ? name : `${name}=None`)).join(', ')}):\n    return ""\n`
}
