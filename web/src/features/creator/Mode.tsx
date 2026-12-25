import { useState } from 'react'
import { hasExtras } from '../../app/extras'
import { useNow } from '../../app/hooks'
import { Button, TextField } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { creator, enterCreatorMode, leaveCreatorMode } from '../../state/creator'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import css from './Creator.module.css'

/** How long the mode lasts without a change. The ring is full then. */
const IDLE_MS = 15 * 60_000

/** Turns Creator Mode on, with the passphrase if one is set. */
export function TurnOn({ focus }: { focus?: boolean }) {
  const t = useT()
  const locked = creator.use((s) => s.value?.locked ?? false)
  const [passphrase, setPassphrase] = useState('')
  const { busy, failed, act } = useAct()
  return (
    <form
      className={css.turnOn}
      onSubmit={(e) => {
        e.preventDefault()
        void act(() => enterCreatorMode(locked ? passphrase : null)).then(() => setPassphrase(''))
      }}
    >
      {locked && (
        <TextField
          type="password"
          autoComplete="current-password"
          data-focus={focus || undefined}
          aria-label={t.creator.passphrase}
          placeholder={t.creator.passphrase}
          value={passphrase}
          onChange={(e) => setPassphrase(e.target.value)}
        />
      )}
      <Button type="submit" icon={hasExtras() ? 'creator' : 'lock'} data-focus={(focus && !locked) || undefined} disabled={busy || (locked && !passphrase)}>
        {t.creator.turnOn}
      </Button>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </form>
  )
}

/** A pair of compasses, or a lock where there is only something to unlock. */
const Emblem = () =>
  hasExtras() ? (
    <>
      <path d="M-1.4-6.5-7.8 12M1.4-6.5 7.8 12M-5.4 5.4a13 13 0 0 0 10.8 0M0-11.6v-1.4" />
      <circle r="2.2" cy="-8.6" />
    </>
  ) : (
    <path d="M-7.5-1.5h15v11h-15zM-4.8-1.5v-3.2a4.8 4.8 0 0 1 9.6 0v3.2" />
  )

/** A ring that empties as the time runs out. */
function Remaining({ until }: { until: number }) {
  const share = Math.min(1, Math.max(0, (until - useNow()) / IDLE_MS))
  return (
    <svg className={css.ring} viewBox="-26 -26 52 52" aria-hidden="true">
      <circle r="22" />
      <circle r="22" pathLength="1" strokeDasharray={`${share} 1`} transform="rotate(-90)" />
      <Emblem />
    </svg>
  )
}

function Minutes({ until }: { until: number }) {
  const t = useT()
  return t.creator.left(Math.max(1, Math.ceil((until - useNow()) / 60_000)))
}

/** Whether changes are possible now, and until when. */
export function Mode({ until }: { until: number | null }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  return (
    <section className={`${css.mode} glass`} data-on={until !== null || undefined}>
      {until === null ? (
        <>
          <svg className={css.ring} viewBox="-26 -26 52 52" aria-hidden="true">
            <circle r="22" />
            <Emblem />
          </svg>
          <div>
            <h2>{t.creator.isOff}</h2>
            <p>{t.creator.offHint}</p>
          </div>
          <TurnOn />
        </>
      ) : (
        <>
          <Remaining until={until} />
          <div>
            <h2>{t.creator.on}</h2>
            <p>
              <Minutes until={until} />
            </p>
          </div>
          <Button disabled={busy} onClick={() => void act(leaveCreatorMode)}>
            {t.creator.turnOff}
          </Button>
          {failed && (
            <p role="alert" className={page.failed}>
              {errorText(t, failed)}
            </p>
          )}
        </>
      )}
    </section>
  )
}
