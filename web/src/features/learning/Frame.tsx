import { useLayoutEffect, useRef } from 'react'
import { NavLink, Outlet, useLocation, useNavigationType } from 'react-router'
import { pathOf } from '../../app/destinations'
import { useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { learned, sources } from '../../state/learning'
import { quizzes } from '../../state/quizzes'
import { Page } from '../Page'
import css from './Learning.module.css'
import { KNOWN, TESTS } from './places'
import { allNotes } from './facts'

/** Told by a link that leads back, so that the list is found where it was left. */
export interface Back {
  /** What was open: the focus goes back to it. */
  from: string
}

/** How far each list was scrolled when something in it was opened. */
const left = new Map<string, number>()

/** Sources, knowledge and tests under one title. */
export function Frame() {
  const t = useT()
  const f = useFormats()
  const { pathname, state } = useLocation()
  const returned = useNavigationType() === 'POP' || (state as Back | null)?.from !== undefined
  const scroller = useRef<HTMLDivElement>(null)
  const count = sources.use((s) => s.value?.filter((source) => source.read_at !== null).length)
  const known = learned.use((s) =>
    s.value?.subjects.flatMap((subject) => subject.topics).reduce((sum, topic) => sum + allNotes(topic.notes), 0),
  )
  const tests = quizzes.use((s) => s.value?.length)
  const parts = [
    { to: pathOf('learning'), name: t.learning.parts.library, count },
    { to: KNOWN, name: t.learning.parts.known, count: known },
    { to: TESTS, name: t.learning.parts.tests, count: tests },
  ]
  useLayoutEffect(() => {
    const view = scroller.current
    if (!view) return
    view.scrollTop = returned ? (left.get(pathname) ?? 0) : 0
    const note = () => left.set(pathname, view.scrollTop)
    view.addEventListener('scroll', note, { passive: true })
    return () => view.removeEventListener('scroll', note)
  }, [pathname, returned])
  return (
    <Page title={t.nav.learning} lead={t.learning.lead} wide scroller={scroller}>
      <nav className={css.parts} aria-label={t.nav.learning}>
        {parts.map(({ to, name, count }) => (
          <NavLink key={to} to={to} end>
            {name}
            {count !== undefined && count > 0 && <span className="reading">{f.number(count)}</span>}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </Page>
  )
}
