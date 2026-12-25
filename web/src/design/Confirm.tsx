import type { ReactNode } from 'react'
import { useAct } from '../state/useAct'
import { errorText, useT } from '../i18n'
import css from './Confirm.module.css'
import { Button, Dialog } from './controls'
import type { IconName } from './Icon'

/** Asks once more before something that cannot be taken back, or that changes a lot. */
export function Confirm({
  open,
  title,
  action,
  icon = 'trash',
  ready = true,
  onConfirm,
  onClose,
  children,
}: {
  open: boolean
  title: string
  /** What the button does, in the same words as the button that led here. */
  action: string
  icon?: IconName
  /** False while something else has to be done first. */
  ready?: boolean
  onConfirm: () => Promise<unknown>
  onClose: () => void
  children: ReactNode
}) {
  const t = useT()
  const { busy, failed, act, setFailed } = useAct()
  const close = () => {
    setFailed(null)
    onClose()
  }
  return (
    <Dialog open={open} onClose={close} title={title}>
      <div className={css.confirm}>
        {children}
        {failed && (
          <p role="alert" className={css.failed}>
            {errorText(t, failed)}
          </p>
        )}
        <div className={css.buttons}>
          <Button data-focus onClick={close}>
            {t.chat.cancel}
          </Button>
          <Button
            icon={icon}
            className={css.danger}
            disabled={busy || !ready}
            onClick={() => void act(onConfirm).then((done) => done && close())}
          >
            {action}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
