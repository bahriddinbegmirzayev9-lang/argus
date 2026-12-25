import { hasExtras } from '../app/extras'
import { useEffect } from 'react'
import { api, type Skill, type SkillVersion } from '../api/client'
import { useActivity } from '../chat/activity'
import { useTalk } from '../chat/talk'
import { proposals } from './proposals'
import { resource } from './resource'
import { useServer } from './server'

export const skills = resource(api.skills)

/** The versions of a skill are never none, and the newest comes first. */
export const newestOf = (skill: Skill): SkillVersion => skill.versions[0]!

export const activeOf = (skill: Skill): SkillVersion | undefined =>
  skill.versions.find((version) => version.number === skill.active)

/** Argus has proposed something, and nobody has decided about it. */
export const waits = (skill: Skill): boolean => newestOf(skill).author === 'assistant' && !newestOf(skill).was_on

/** Whether a proposal waits for the user. */
export const useProposed = (): boolean => skills.use((s) => s.value?.some(waits) ?? false)

/** Looks for proposals and for what stands out: when an answer here has proposed something, and when one begins or ends. */
export function useProposals() {
  const online = useServer((s) => s.online)
  const running = useActivity((s) => s.runs.map((run) => run.id).join(' '))
  const here = useTalk((s) => s.live?.steps.findLast((step) => step.tool === 'propose_skill' && step.status === 'done')?.id)
  useEffect(() => {
    if (!online || !hasExtras()) return
    void skills.load()
    void proposals.load()
  }, [online, running, here])
}
