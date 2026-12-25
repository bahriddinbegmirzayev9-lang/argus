import { useId } from 'react'
import type { Permissions } from '../../api/client'
import { Switch } from '../../design/controls'
import { useT } from '../../i18n'
import page from '../page.module.css'

const NAMES = ['screen', 'control', 'commands'] as const
/** What the user can allow for good, so that they are not asked about these any more. */
const SETTLED_BY = { control: 'buttons', commands: 'commands' } as const

/** What the assistant may do with the computer itself. All of it is off until the user turns it on. */
export function ComputerSwitches({ given, set }: { given: Permissions; set: (wanted: Partial<Permissions>) => void }) {
  const t = useT()
  const id = useId()
  const change = (name: (typeof NAMES)[number], on: boolean) => {
    // Whoever cannot see what is there cannot use it either.
    if (name === 'control' && on) set({ screen: true, control: true })
    else if (name === 'screen' && !on) set({ screen: false, control: false })
    else set({ [name]: on })
  }
  const hint = (name: (typeof NAMES)[number]) => {
    if (given.autonomy !== 'full') return t.desktop[`${name}Hint`]
    return name !== 'screen' && given.always.includes(SETTLED_BY[name]) ? t.desktop.alwaysHints[name] : t.desktop.fullHints[name]
  }
  return NAMES.map((name) => (
    <div key={name} className={page.row}>
      <div>
        <h3 id={`${id}-${name}`}>{t.desktop[name]}</h3>
        <p className={page.muted}>{hint(name)}</p>
        {name === 'control' && !given.screen && <p className={page.muted}>{t.desktop.controlNeeds}</p>}
      </div>
      <Switch
        labelledBy={`${id}-${name}`}
        checked={given[name]}
        disabled={!given.acting}
        onChange={(on) => change(name, on)}
      />
    </div>
  ))
}
