import type { Source, Work } from '../../api/client'
import { paint } from './parts'
import css from './Coverage.module.css'

/** How far a piece of work has come. Light moves along it for as long as nobody can know. */
export const Progress = ({ work }: { work: Work }) =>
  work.state === 'running' && (
    <i
      className={css.progress}
      data-unknown={work.progress === null || undefined}
      style={work.progress === null ? undefined : { width: `${work.progress * 100}%` }}
    />
  )

/** How much of a source was read, and how much of it was studied. What is unknown stays hollow. */
export const Coverage = ({ source, work }: { source: Source; work: Work | null }) => (
  <span className={css.strip} aria-hidden="true">
    <span style={{ backgroundImage: paint(source) }} />
    {work && <Progress work={work} />}
  </span>
)
