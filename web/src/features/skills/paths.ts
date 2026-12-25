import { pathOf } from '../../app/destinations'

export const NEW_SKILL = `${pathOf('skills')}/new`

/** The page of a skill, or of one of its versions. */
export const skillPath = (id: string, version?: number) =>
  `${pathOf('skills')}/${id}${version === undefined ? '' : `?v=${version}`}`

export const editPath = (id: string, version: number) => `${pathOf('skills')}/${id}/edit?v=${version}`
