import { api } from '../api/client'
import { resource } from './resource'

/** What has stood out in the work of the last weeks, and what was proposed because of it. */
export const proposals = resource(api.proposals)

/** Whether something waits for the user there. */
export const useStoodOut = (): boolean =>
  proposals.use((s) => s.value !== null && s.value.observations.length + s.value.proposals.length > 0)
