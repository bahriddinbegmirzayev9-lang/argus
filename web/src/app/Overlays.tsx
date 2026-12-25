import { NavLink } from 'react-router'
import { Dialog, Key } from '../design/controls'
import { Icon } from '../design/Icon'
import { useT } from '../i18n'
import { useStoodOut } from '../state/proposals'
import { useProposed } from '../state/skills'
import { CommandField } from './CommandField'
import { destinations, GROUPS } from './destinations'
import css from './Shell.module.css'
import { useUi } from './ui'

export function Overlays() {
  const t = useT()
  const { overlay, open } = useUi()
  const proposed = useProposed()
  const stoodOut = useStoodOut()
  const close = () => open(null)
  return (
    <>
      <Dialog open={overlay === 'commands'} onClose={close} title={t.commands.title} hideTitle>
        <CommandField onDone={close} />
      </Dialog>

      <Dialog open={overlay === 'shortcuts'} onClose={close} title={t.shortcuts.title}>
        <dl className={css.shortcuts}>
          <div><dt>{t.shortcuts.palette}</dt><dd><Key>Ctrl</Key><Key>K</Key></dd></div>
          <div><dt>{t.shortcuts.focus}</dt><dd><Key>/</Key></dd></div>
          <div><dt>{t.shortcuts.stop}</dt><dd><Key>Esc</Key></dd></div>
          <div><dt>{t.shortcuts.leave}</dt><dd><Key>Esc</Key></dd></div>
          <div><dt>{t.shortcuts.help}</dt><dd><Key>?</Key></dd></div>
        </dl>
        <h3 className={css.shortcutsHead}>{t.shortcuts.goThen}</h3>
        <dl className={`${css.shortcuts} ${css.twoColumns}`}>
          {destinations().map((d) => (
            <div key={d.id}><dt>{t.nav[d.id]}</dt><dd><Key>{d.key.toUpperCase()}</Key></dd></div>
          ))}
        </dl>
      </Dialog>

      <Dialog open={overlay === 'sections'} onClose={close} title={t.shell.allSections}>
        <nav aria-label={t.shell.allSections} className={css.sections}>
          {GROUPS.map((group) => (
            <div key={group}>
              <h3>{t.groups[group]}</h3>
              <ul>
                {destinations().filter((d) => d.group === group).map((d) => (
                  <li key={d.id}>
                    <NavLink to={d.path} end={d.path === '/'} onClick={close} className={css.sectionLink}>
                      <Icon name={d.id} />
                      <span>{t.nav[d.id]}</span>
                      {d.id === 'skills' && proposed && <small>{t.skills.groups.waiting}</small>}
                      {d.id === 'creator' && stoodOut && <small>{t.proposals.title}</small>}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
      </Dialog>
    </>
  )
}
