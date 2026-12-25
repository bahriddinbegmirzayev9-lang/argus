import { Link } from 'react-router'
import { IconButton } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { endLive, useLive } from '../../state/live'
import { nextModel, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import css from './LiveStrip.module.css'

/** While Argus watches the screen: what it sees there, and how to end that. Also why it could not, or has stopped. */
export function LiveStrip() {
  const t = useT()
  const { sees, starting, ended, problem } = useLive()
  const model = nextModel(useServer((s) => s.models), useSettings((s) => s.model))
  if (!sees && !starting && !ended && !problem) return null
  const forbidden = problem === 'protected'
  return (
    <div className={css.strip} role="group" aria-label={t.live.name} data-on={sees !== null || undefined}>
      <Icon name="eye" size={18} />
      <p>
        <span role="status">
          {sees ? (sees.program ? t.live.sees : t.live.nothing)
          : starting ? t.live.starting
          : forbidden ? t.live.forbidden
          : problem ? errorText(t, problem)
          : t.live.ended[ended!]}
        </span>
        {sees?.program && (
          <q title={sees.title ?? undefined}>
            {sees.program}
            {sees.title && sees.title !== sees.program && `: ${sees.title}`}
          </q>
        )}
        {forbidden && <Link to="/security">{t.live.allow}</Link>}
        {sees && model && !model.vision && <small>{t.live.namesOnly(model.label)}</small>}
      </p>
      <IconButton icon="close" label={sees || starting ? t.live.end : t.shell.close} onClick={endLive} />
    </div>
  )
}
