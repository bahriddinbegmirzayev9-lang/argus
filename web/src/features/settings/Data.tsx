import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { api, type Backup } from '../../api/client'
import { openAnew } from '../../app/reload'
import { say } from '../../app/ui'
import { Confirm } from '../../design/Confirm'
import { Button, IconButton, SaveLink, Switch } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { backups } from '../../state/backups'
import { creator } from '../../state/creator'
import { useAct } from '../../state/useAct'
import { TurnOn } from '../creator/Mode'
import page from '../page.module.css'
import { Panel } from '../Page'
import css from './Data.module.css'

/** How many backups are shown before the user asks for more. */
const FIRST = 5
/** Added to the address after going back to a backup, because the page is loaded anew then. */
const RESTORED = '?restored'

function Restore({ backup, onClose }: { backup: Backup | null; onClose: () => void }) {
  const t = useT()
  const f = useFormats()
  const on = creator.useLoaded().value?.until != null
  return (
    <Confirm
      open={backup !== null}
      title={t.data.restoreTitle}
      action={t.data.restore}
      icon="undo"
      ready={on}
      onClose={onClose}
      onConfirm={async () => {
        if (backup) await api.restore(backup.id)
        openAnew(`/settings${RESTORED}`)
      }}
    >
      <p>{backup && t.data.restoreText(f.complete(backup.made_at))}</p>
      {!on && (
        <div className={css.mode}>
          <p>{t.data.restoreMode}</p>
          <TurnOn focus />
        </div>
      )}
    </Confirm>
  )
}

function Backups() {
  const t = useT()
  const f = useFormats()
  const { value, failed } = backups.useLoaded()
  const { busy, failed: refused, act } = useAct()
  const [all, setAll] = useState(false)
  const [restoring, setRestoring] = useState<Backup | null>(null)
  const [removing, setRemoving] = useState<Backup | null>(null)
  if (!value) return failed && <p role="alert">{errorText(t, failed)}</p>
  const shown = all ? value.backups : value.backups.slice(0, FIRST)
  return (
    <>
      <div className={page.row}>
        <div>
          <h3 id="daily">{t.data.daily}</h3>
          <p className={page.muted}>{t.data.dailyHint(value.kept)}</p>
        </div>
        <Switch
          labelledBy="daily"
          checked={value.policy.daily}
          onChange={(daily) => void act(() => backups.alter(api.setBackupPolicy({ daily })))}
        />
      </div>
      <div className={css.backups}>
        {shown.length === 0 && <p className={page.muted}>{t.data.none}</p>}
        <ul>
          {shown.map((backup) => (
            <li key={backup.id}>
              <div>
                <strong>{f.complete(backup.made_at)}</strong> <small>{t.data.reasons[backup.reason]}</small>
                <small>
                  {t.data.holds(backup.conversations, backup.memories, backup.sources)}, {f.size(backup.bytes)}
                </small>
              </div>
              <Button quiet icon="undo" onClick={() => setRestoring(backup)}>
                {t.data.restore}
              </Button>
              <IconButton
                icon="trash"
                label={`${t.data.remove}: ${f.complete(backup.made_at)}`}
                onClick={() => setRemoving(backup)}
              />
            </li>
          ))}
        </ul>
        <div className={page.actions}>
          <Button icon="plus" disabled={busy} onClick={() => void act(() => backups.alter(api.makeBackup()))}>
            {t.data.now}
          </Button>
          {shown.length < value.backups.length && (
            <Button quiet onClick={() => setAll(true)}>
              {t.history.more}
            </Button>
          )}
        </div>
        {refused && (
          <p role="alert" className={page.failed}>
            {errorText(t, refused)}
          </p>
        )}
        <p className={page.muted}>
          {t.data.folder} <code>{value.folder}</code>
        </p>
      </div>
      <Restore backup={restoring} onClose={() => setRestoring(null)} />
      <Confirm
        open={removing !== null}
        title={t.data.removeTitle}
        action={t.data.remove}
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          if (removing) await backups.alter(api.removeBackup(removing.id))
        }}
      >
        <p>{removing && t.data.removeText(f.complete(removing.made_at))}</p>
      </Confirm>
    </>
  )
}

/** Keeping everything safe, going back to how it was, and taking it elsewhere. */
export function DataSettings() {
  const t = useT()
  const section = useRef<HTMLDivElement>(null)
  const { hash, search } = useLocation()
  const navigate = useNavigate()
  const loaded = backups.use((s) => s.value !== null)
  useEffect(() => {
    // Before the backups are known, there may be too little below to scroll that far.
    if (hash === '#data') section.current?.scrollIntoView({ block: 'start' })
  }, [hash, loaded])
  useEffect(() => {
    if (search !== RESTORED) return
    say(t.data.restored)
    void navigate('/settings', { replace: true })
  }, [search, navigate, t])
  return (
    <div ref={section} id="data" className={css.section}>
      <Panel title={t.data.title}>
        <Backups />
        <div className={`${page.row} ${css.export}`}>
          <div>
            <h3>{t.data.export}</h3>
            <p className={page.muted}>{t.data.exportHint}</p>
          </div>
          <SaveLink href={api.everythingUrl}>{t.data.exportAction}</SaveLink>
        </div>
      </Panel>
    </div>
  )
}
