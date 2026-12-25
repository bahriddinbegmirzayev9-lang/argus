import { api, type PermissionOverview } from '../../api/client'
import { Button } from '../../design/controls'
import { useT } from '../../i18n'
import { Care } from '../computer/ScreenMap'
import page from '../page.module.css'
import { Panel } from '../Page'
import { inWords } from './Always'
import css from './Security.module.css'
import type { Permit } from './usePermit'

const PARTS = [
  ['does', 'usual'],
  ['asks', 'each'],
  ['closed', 'hidden'],
] as const

/** Everything that can be given with one button, and all of it back with another. What it means is said beforehand. */
export function FullControl({ overview: { full, permissions }, permit: change }: { overview: PermissionOverview; permit: Permit }) {
  const t = useT()
  const words = t.security.full
  return (
    <Panel title={words.title}>
      <p role="status" className={css.howFull}>
        {words.states[full]}
      </p>
      <dl className={css.parts}>
        {PARTS.map(([part, care]) => (
          <div key={part}>
            <dt>
              <Care care={care} />
              {words[part]}
            </dt>
            <dd>{words.about[part]}</dd>
            {part === 'asks' && permissions.always.length > 0 && <dd>{words.allowed(inWords(t, permissions))}</dd>}
          </div>
        ))}
      </dl>
      <p className={css.leaves}>{words.leaves}</p>
      <div className={page.actions}>
        {full !== 'yes' && (
          <Button icon="lock" onClick={() => change(api.giveFullControl, true)}>
            {full === 'no' ? words.give : words.complete}
          </Button>
        )}
        {full !== 'no' && <Button onClick={() => change(api.takeFullControlBack, false)}>{words.takeBack}</Button>}
      </div>
    </Panel>
  )
}
