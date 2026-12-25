import { motion } from 'motion/react'
import { Link, useLocation } from 'react-router'
import { IconButton } from '../design/controls'
import { Icon, Mark } from '../design/Icon'
import { useT } from '../i18n'
import { useSettings } from '../state/settings'
import { useStoodOut } from '../state/proposals'
import { useProposed } from '../state/skills'
import { DESTINATIONS, destinations, GROUPS, sectionOf, type DestinationId } from './destinations'
import { PRODUCT } from './product'
import css from './Shell.module.css'
import { useUi } from './ui'

/** Marks the section the user is in, also while a single conversation of it is open. */
function useHere(): (id: DestinationId) => 'page' | 'true' | undefined {
  const { pathname } = useLocation()
  const here = sectionOf(pathname)
  return (id) => {
    if (id !== here) return undefined
    return DESTINATIONS.some((d) => d.path === pathname) ? 'page' : 'true'
  }
}

/** Wide screens: a glass rail, with or without labels. */
export function Rail({ canExpand }: { canExpand: boolean }) {
  const t = useT()
  const { railExpanded, update } = useSettings()
  const expanded = canExpand && railExpanded
  const here = useHere()
  const proposed = useProposed()
  const stoodOut = useStoodOut()
  return (
    <nav aria-label={t.shell.mainNav} className={`${css.rail} glass`} data-expanded={expanded}>
      <Link to="/" className={css.brand} aria-label={`${PRODUCT.name}: ${t.nav.home}`}>
        <Mark />
        {expanded && <span>{PRODUCT.name}</span>}
      </Link>
      <div className={css.groups}>
        {GROUPS.map((group) => (
          <ul key={group} aria-label={t.groups[group]}>
            {destinations().filter((d) => d.group === group).map((d) => {
              const name = t.nav[d.id]
              const note = (d.id === 'skills' ? proposed && t.skills.groups.waiting : d.id === 'creator' && stoodOut && t.proposals.title) || null
              return (
                <li key={d.id}>
                  <Link
                    to={d.path}
                    aria-current={here(d.id)}
                    className={css.link}
                    data-asks={note !== null || undefined}
                    title={expanded ? (note ?? undefined) : note ? `${name}: ${note}` : name}
                    aria-label={note ? `${name}, ${note}` : name}
                  >
                    {here(d.id) && (
                      <motion.span
                        layoutId="rail-light"
                        className={css.here}
                        transition={{ type: 'spring', stiffness: 420, damping: 38 }}
                      />
                    )}
                    <Icon name={d.id} />
                    {expanded && <span>{name}</span>}
                  </Link>
                </li>
              )
            })}
          </ul>
        ))}
      </div>
      {canExpand && (
        <IconButton
          icon="chevron"
          className={css.fold}
          label={expanded ? t.shell.collapse : t.shell.expand}
          aria-expanded={expanded}
          onClick={() => update({ railExpanded: !railExpanded })}
        />
      )}
    </nav>
  )
}

const TABS = ['home', 'conversations', 'command', 'settings'] as const

/** Phones: the four most used sections, and a sheet with everything. */
export function TabBar() {
  const t = useT()
  const open = useUi((s) => s.open)
  const here = useHere()
  return (
    <nav aria-label={t.shell.mainNav} className={`${css.tabs} glass`}>
      {TABS.map((id) => {
        const d = DESTINATIONS.find((x) => x.id === id)!
        return (
          <Link key={id} to={d.path} aria-current={here(id)} className={css.tab} aria-label={t.nav[id]}>
            <Icon name={id} size={22} />
            <span>{t.navShort[id]}</span>
          </Link>
        )
      })}
      <button type="button" className={css.tab} aria-label={t.shell.allSections} onClick={() => open('sections')}>
        <Icon name="all" size={22} />
        <span>{t.navShort.all}</span>
      </button>
    </nav>
  )
}
