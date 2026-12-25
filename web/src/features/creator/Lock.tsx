import { useState } from 'react'
import { api } from '../../api/client'
import { FORGET_PASSPHRASE } from '../../app/product'
import { Button, Dialog, TextField } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { asCreator } from '../../state/creator'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { Panel } from '../Page'
import css from './Creator.module.css'

const SHORTEST = 8
const LONGEST = 200

function NewPassphrase({ onClose }: { onClose: () => void }) {
  const t = useT()
  const [first, setFirst] = useState('')
  const [second, setSecond] = useState('')
  const { busy, failed, act } = useAct()
  const differs = second !== '' && !first.startsWith(second)
  return (
    <form
      className={css.dialog}
      onSubmit={(e) => {
        e.preventDefault()
        void act(() => asCreator(api.setPassphrase(first))).then((done) => done && onClose())
      }}
    >
      <TextField
        type="password"
        autoComplete="new-password"
        data-focus
        aria-label={t.creator.lockNew}
        placeholder={t.creator.lockNew}
        maxLength={LONGEST}
        value={first}
        onChange={(e) => setFirst(e.target.value)}
      />
      <TextField
        type="password"
        autoComplete="new-password"
        aria-label={t.creator.lockAgain}
        placeholder={t.creator.lockAgain}
        maxLength={LONGEST}
        value={second}
        onChange={(e) => setSecond(e.target.value)}
      />
      <p>
        {t.creator.lockForgotten} <code>{FORGET_PASSPHRASE}</code>
      </p>
      {(differs || failed) && (
        <p role="alert" className={page.failed}>
          {failed ? errorText(t, failed) : t.creator.lockDiffers}
        </p>
      )}
      <div className={css.confirm}>
        <Button onClick={onClose}>{t.chat.cancel}</Button>
        <Button type="submit" icon="lock" disabled={busy || first.length < SHORTEST || first !== second}>
          {t.history.save}
        </Button>
      </div>
    </form>
  )
}

export function Lock({ locked, on }: { locked: boolean; on: boolean }) {
  const t = useT()
  const [asking, setAsking] = useState(false)
  const { busy, failed, act } = useAct()
  return (
    <Panel title={t.creator.lock}>
      <div className={css.lock}>
        <p>{locked ? t.creator.locked : t.creator.unlocked}</p>
        <p className={page.muted}>{t.creator.lockHint}</p>
        {on && (
          <div className={page.actions}>
            <Button icon="lock" onClick={() => setAsking(true)}>
              {locked ? t.creator.lockChange : t.creator.lockSet}
            </Button>
            {locked && (
              <Button quiet disabled={busy} onClick={() => void act(() => asCreator(api.setPassphrase(null)))}>
                {t.creator.lockRemove}
              </Button>
            )}
          </div>
        )}
        {failed && (
          <p role="alert" className={page.failed}>
            {errorText(t, failed)}
          </p>
        )}
      </div>
      <Dialog
        open={asking}
        onClose={() => setAsking(false)}
        title={locked ? t.creator.lockChange : t.creator.lockSet}
      >
        <NewPassphrase onClose={() => setAsking(false)} />
      </Dialog>
    </Panel>
  )
}
