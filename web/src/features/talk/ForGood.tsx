import { useId } from 'react'
import { api, type Step } from '../../api/client'
import { Button } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { allowForGood } from '../../state/permissions'
import { usePermit } from '../security/usePermit'
import css from './Approval.module.css'
import { useArmed } from './useArmed'

/** What "always" would cover, said in full before it holds. Then this step is allowed too. */
export function ForGood({ step, onBack, onDecided }: { step: Step; onBack: () => void; onDecided?: () => void }) {
  const t = useT()
  const id = useId()
  const armed = useArmed()
  const { busy, change, trouble, dialog } = usePermit()
  const kinds = step.preview?.always ?? []
  const waits = { 'aria-disabled': !armed || busy || undefined }
  const allow = () => {
    if (!armed || busy) return
    change(async () => {
      const now = await allowForGood(kinds)
      await api.decide(step.id, { decision: 'once', words: '' })
      onDecided?.()
      return now
    }, true)
  }
  return (
    <div className={css.forGood} role="group" aria-labelledby={id}>
      <p id={id}>{t.approval.forGood.title}</p>
      <ul>
        {kinds.map((kind) => (
          <li key={kind}>
            <strong>{t.security.always.kinds[kind].name}</strong>
            <small>{t.security.always.kinds[kind].about}</small>
          </li>
        ))}
      </ul>
      <p className={css.reason}>{t.approval.forGood.back}</p>
      <div className={css.choices}>
        <Button autoFocus onClick={onBack}>
          {t.chat.cancel}
        </Button>
        <Button icon="lock" {...waits} onClick={allow}>
          {t.approval.forGood.yes}
        </Button>
      </div>
      {trouble && (
        <p role="alert" className={css.warning}>
          {errorText(t, trouble)}
        </p>
      )}
      {dialog}
    </div>
  )
}
