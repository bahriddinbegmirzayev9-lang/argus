import { Link } from 'react-router'
import type { Step } from '../../api/client'
import { Icon } from '../../design/Icon'
import { useT } from '../../i18n'
import { newestOf, skills, waits } from '../../state/skills'
import { skillPath } from './paths'
import css from './Skills.module.css'

/** Skills that an answer has proposed, and what has become of them. The decision is made on their own page. */
export function Offers({ steps }: { steps: readonly Step[] }) {
  const t = useT()
  const { value: all } = skills.useLoaded()
  const ids = new Set(steps.flatMap((step) => (step.tool === 'propose_skill' ? step.touched.map((thing) => thing.id) : [])))
  const found = all?.filter((skill) => ids.has(skill.id)) ?? []
  if (found.length === 0) return null
  return (
    <ul className={css.offers}>
      {found.map((skill) => {
        const newest = newestOf(skill)
        const fine = newest.results.filter((result) => result.passed).length
        const state = !waits(skill)
          ? skill.active === null
            ? t.skills.groups.off
            : t.skills.groups.on
          : newest.results.length > 0
            ? t.skills.passed(fine, newest.results.length)
            : t.skills.outcome.none
        return (
          <li key={skill.id}>
            <Icon name="skills" />
            <div>
              <strong>
                {t.skills.offered}: {newest.name}
              </strong>
              <p>{newest.reason || newest.purpose}</p>
              <small>{state}</small>
            </div>
            <Link className={css.review} to={skillPath(skill.id)}>
              {t.skills.review}
            </Link>
          </li>
        )
      })}
    </ul>
  )
}
