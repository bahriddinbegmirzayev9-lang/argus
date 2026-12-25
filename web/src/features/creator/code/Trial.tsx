import type { CodeTrial } from '../../../api/client'
import { useNow } from '../../../app/hooks'
import { say } from '../../../app/ui'
import { Button } from '../../../design/controls'
import { errorText, useT } from '../../../i18n'
import { clock } from '../../../i18n/formats'
import { decideTrial, useRestart } from '../../../state/code'
import { useAct } from '../../../state/useAct'
import page from '../../page.module.css'
import css from './Trial.module.css'

function Left({ until }: { until: number }) {
  const t = useT()
  return t.code.trial.left(clock(Math.max(0, until - useNow())))
}

function Asking({ trial }: { trial: CodeTrial }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const title = t.code.trial.title(trial.number)
  return (
    <section className={css.trial} aria-label={title}>
      <div>
        <p role="status">{title}</p>
        <small>
          {trial.title && `${trial.title} · `}
          <Left until={trial.until} />
        </small>
        {failed && (
          <p role="alert" className={page.failed}>
            {errorText(t, failed)}
          </p>
        )}
      </div>
      <div>
        <Button icon="check" disabled={busy} onClick={() => void act(() => decideTrial(true)).then((done) => done && say(t.code.trial.kept))}>
          {t.code.trial.keep}
        </Button>
        <Button quiet disabled={busy} onClick={() => void act(() => decideTrial(false))}>
          {t.code.trial.back}
        </Button>
      </div>
    </section>
  )
}

/** On every page: another version of the program is on trial, and goes by itself unless somebody says that it works. */
export function TrialBar() {
  const t = useT()
  const { trial, leaving } = useRestart()
  if (leaving !== null) {
    return (
      <div className={css.trial}>
        <p role="status">{t.code.page.installing}</p>
      </div>
    )
  }
  return trial && <Asking key={trial.number} trial={trial} />
}
