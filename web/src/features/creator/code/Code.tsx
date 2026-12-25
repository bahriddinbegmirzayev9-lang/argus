import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, type CodeChange, type CodeVersion } from '../../../api/client'
import { Confirm } from '../../../design/Confirm'
import { Button } from '../../../design/controls'
import { errorText, useT } from '../../../i18n'
import { useFormats } from '../../../i18n/formats'
import { code, restartWith, useRestart, wayOf } from '../../../state/code'
import { nextModel, useServer } from '../../../state/server'
import { useSettings } from '../../../state/settings'
import page from '../../page.module.css'
import { Panel } from '../../Page'
import { MessageField } from '../../talk/MessageField'
import form from '../Creator.module.css'
import { useCreatorAct } from '../useCreatorAct'
import css from './Code.module.css'
import { changePath } from './paths'

const LONGEST = 4000

/** Written, tested, in use: how far a change has come, small. */
export function SmallWay({ change }: { change: CodeChange }) {
  const way = wayOf(change)
  const tested = change.status === 'installed' || (change.checks?.every((check) => check.passed) ?? false)
  return (
    <span className={css.way} aria-hidden="true">
      <i data-done={way !== 'empty' || undefined} />
      <i data-done={tested || undefined} />
      <i data-done={change.status === 'installed' || undefined} />
    </span>
  )
}

function Open({ change }: { change: CodeChange }) {
  const t = useT()
  const f = useFormats()
  const about = [
    t.code.states[wayOf(change)],
    change.files.length > 0 && t.code.files(change.files.length),
    f.moment(change.updated_at),
  ]
  return (
    <li>
      <SmallWay change={change} />
      <div>
        <Link to={changePath(change.id)}>{change.wish}</Link>
        <small>{about.filter(Boolean).join(', ')}</small>
      </div>
    </li>
  )
}

function Version({ version, current, onWant }: { version: CodeVersion; current: boolean; onWant: (() => void) | null }) {
  const t = useT()
  const f = useFormats()
  return (
    <li data-on={current || undefined}>
      <div>
        <strong>{t.code.version(version.number)}</strong>
        {version.title ? (
          version.change_id ? (
            <Link to={changePath(version.change_id)}>{version.title}</Link>
          ) : (
            <span>{version.title}</span>
          )
        ) : (
          version.number > 1 && <span>{t.code.other}</span>
        )}
        <small>{[f.moment(version.at), current ? t.code.current : !version.stayed && t.code.notStayed].filter(Boolean).join(', ')}</small>
      </div>
      {!current && onWant && (
        <Button quiet onClick={onWant}>
          {t.code.goBack}
        </Button>
      )}
    </li>
  )
}

/** Changing the program itself: always on a copy, with tests, and with a way back. */
export function CodePanel({ first }: { first: string }) {
  const t = useT()
  const navigate = useNavigate()
  const { value, failed: notLoaded } = code.useLoaded()
  const [text, setText] = useState(first)
  const [wanted, setWanted] = useState<number | null>(null)
  const { busy, failed, change, mode } = useCreatorAct(t.proposals.mode)
  const models = useServer((s) => s.models)
  const chosen = useSettings((s) => s.model)
  const leaving = useRestart((s) => s.leaving !== null)
  const model = nextModel(models, chosen)
  const wish = text.trim()
  const ready = !busy && !leaving && wish !== '' && model !== null
  const begin = () => {
    if (!ready) return
    change(async () => {
      const conversation = await code.alter(api.beginChange(wish, model.id))
      setText('')
      await navigate(`/c/${conversation.id}`)
    })
  }
  const opened = value?.changes.filter((one) => one.status === 'open') ?? []
  const trouble = failed ?? (value ? null : notLoaded)
  return (
    <Panel title={t.code.title}>
      <p className={page.muted}>{t.code.lead}</p>
      {value && value.missing.length > 0 && (
        <div className={css.missing}>
          <p>{t.code.missing}</p>
          <ul className={page.list}>
            {value.missing.map((need) => (
              <li key={need}>{t.code.needs[need]}</li>
            ))}
          </ul>
        </div>
      )}
      {value?.missing.length === 0 && (
        <div className={css.wish}>
          <div className={form.command}>
            <MessageField
              autoFocus={first !== ''}
              aria-label={t.code.wish}
              placeholder={t.code.placeholder}
              maxLength={LONGEST}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onSubmit={begin}
            />
            <Button disabled={!ready} onClick={begin}>
              {t.code.begin}
            </Button>
          </div>
          {/* If there is no model, the command field above says why. */}
          {model && <p className={page.muted}>{t.code.beginHint(model.label)}</p>}
        </div>
      )}
      {trouble && (
        <p role="alert" className={page.failed}>
          {errorText(t, trouble)}
        </p>
      )}
      {opened.length > 0 && (
        <section className={css.part}>
          <h3>{t.code.open}</h3>
          <ul className={css.rows}>
            {opened.map((one) => (
              <Open key={one.id} change={one} />
            ))}
          </ul>
        </section>
      )}
      {value && (
        <section className={css.part}>
          <h3>{t.code.versions}</h3>
          {!value.can_restart && <p className={page.muted}>{t.code.noRestart}</p>}
          {value.versions.length === 0 ? (
            <p className={page.muted}>{t.code.noVersions}</p>
          ) : (
            <>
              {value.current === null && <p className={page.muted}>{t.code.unknown}</p>}
              <ul className={css.versions}>
                {value.versions.map((version) => (
                  <Version
                    key={version.number}
                    version={version}
                    current={version.number === value.current}
                    onWant={value.can_restart && !busy && !leaving ? () => setWanted(version.number) : null}
                  />
                ))}
              </ul>
            </>
          )}
        </section>
      )}
      <Confirm
        open={wanted !== null}
        title={t.code.goBackTitle(wanted ?? 0)}
        action={t.code.goBack}
        icon="again"
        onClose={() => setWanted(null)}
        onConfirm={() => {
          if (wanted !== null) change(() => restartWith(() => api.goBackTo(wanted)))
          return Promise.resolve()
        }}
      >
        <p>{t.code.goBackText}</p>
        <p>{t.code.trialText}</p>
      </Confirm>
      {mode}
    </Panel>
  )
}
