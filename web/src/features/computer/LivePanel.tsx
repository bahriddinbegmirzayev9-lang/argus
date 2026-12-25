import { Button } from '../../design/controls'
import { useT } from '../../i18n'
import { Panel } from '../Page'
import { toggleLive, useLive } from '../../state/live'
import { LiveStrip } from '../talk/LiveStrip'
import page from '../page.module.css'
import css from './Computer.module.css'

/** Lets Argus watch the screen, and says what that means. */
export function LivePanel() {
  const t = useT()
  const on = useLive((s) => s.sees !== null || s.starting)
  return (
    <Panel title={t.live.name}>
      <p className={css.wide}>{t.live.about}</p>
      <p className={page.muted}>{t.live.limits}</p>
      <LiveStrip />
      <div className={css.start}>
        <Button icon="eye" onClick={toggleLive}>
          {on ? t.live.end : t.live.start}
        </Button>
      </div>
    </Panel>
  )
}
