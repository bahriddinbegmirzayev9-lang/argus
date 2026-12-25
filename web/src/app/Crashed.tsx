import { Button } from '../design/controls'
import { useT } from '../i18n'
import css from './Shell.module.css'

/** Shown instead of what could not be drawn. */
export function Crashed() {
  const t = useT()
  return (
    <div role="alert" className={css.crashed}>
      <h1>{t.shell.crashed}</h1>
      <p>{t.shell.crashedHint}</p>
      <Button onClick={() => window.location.reload()}>{t.shell.reload}</Button>
    </div>
  )
}
