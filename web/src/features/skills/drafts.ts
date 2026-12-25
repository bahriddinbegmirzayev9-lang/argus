import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'
import type { SkillText } from '../../api/client'

type Test = SkillText['tests'][number]
export type Kind = 'guide' | 'program'

/** A skill as it stands in its form. What belongs to the other kind is kept while the kind is changed. */
export interface SkillDraft extends Omit<SkillText, 'program' | 'tests'> {
  kind: Kind
  program: string
  tests: Record<Kind, Test[]>
}

export const EMPTY_TEST: Test = { given: '', expect: '' }

export const draftFrom = ({ program, tests, ...rest }: SkillText): SkillDraft => {
  const kind = program === null ? 'guide' : 'program'
  return { ...rest, kind, program: program ?? '', tests: { guide: [EMPTY_TEST], program: [EMPTY_TEST], [kind]: tests } }
}

const isEmpty = ({ given, expect }: Test) => !given.trim() && !expect.trim()
const isComplete = (test: Test) => test.expect.trim() !== '' && test.given.trim() !== ''

/** What is saved. Tests that nobody has filled in are left out. */
export function textFrom({ kind, program, tests, ...rest }: SkillDraft): SkillText {
  const kept = tests[kind].filter((test) => !isEmpty(test) && !(kind === 'program' && !test.expect.trim() && test.given === '{}'))
  return kind === 'guide'
    ? { ...rest, program: null, inputs: [], makes_files: false, tests: kept }
    : { ...rest, program, tests: kept.map((test) => ({ ...test, given: test.given.trim() || '{}' })) }
}

const NAME = /^[a-z][a-z0-9_]{0,30}$/
export const isInputName = (name: string) => NAME.test(name)

export function isReady(draft: SkillDraft): boolean {
  const { name, purpose, guide, program, inputs, tests } = textFrom(draft)
  const names = inputs.map((input) => input.name)
  return (
    name.trim().length >= 2 &&
    purpose.trim() !== '' &&
    (program === null ? guide : program).trim() !== '' &&
    names.every(isInputName) &&
    new Set(names).size === names.length &&
    tests.every(isComplete)
  )
}

/** What has been written but not saved, by the skill that it belongs to. It survives moving around and reloading. */
export const useSkillDrafts = create<{ drafts: Partial<Record<string, SkillDraft>> }>()(
  persist(() => ({ drafts: {} }), { name: 'zehn.skills', storage: createJSONStorage(() => sessionStorage) }),
)

export const keepDraft = (place: string, draft: SkillDraft | undefined) =>
  useSkillDrafts.setState(({ drafts }) => ({ drafts: { ...drafts, [place]: draft } }))
