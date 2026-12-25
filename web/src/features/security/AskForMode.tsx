import { useEffect } from 'react'
import { hasExtras } from '../../app/extras'
import { Dialog } from '../../design/controls'
import { useT } from '../../i18n'
import { useCreatorUntil } from '../../state/creator'
import { TurnOn } from '../creator/Mode'
import css from './Security.module.css'

/** Some changes need Creator Mode. As soon as it is on, the change that led here is made. */
export function AskForMode({
  open,
  text,
  onClose,
  onReady,
}: {
  open: boolean
  /** Why it is needed, if it is not about permissions. */
  text?: string
  onClose: () => void
  onReady: () => void
}) {
  const t = useT()
  const on = useCreatorUntil() !== null
  useEffect(() => {
    if (open && on) onReady()
  }, [open, on, onReady])
  return (
    <Dialog open={open && !on} onClose={onClose} title={hasExtras() ? t.creator.on : t.creator.turnOn}>
      <div className={css.dialog}>
        <p>{text ?? t.security.more}</p>
        <TurnOn focus />
      </div>
    </Dialog>
  )
}
