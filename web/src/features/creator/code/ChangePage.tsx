import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, type ChangedFile, type CodeChange, type CodeCheck } from '../../../api/client'
import { pathOf } from '../../../app/destinations'
import { say } from '../../../app/ui'
import { writeDraft } from '../../../chat/drafts'
import { Confirm } from '../../../design/Confirm'
import { Button } from '../../../design/controls'
import { Icon } from '../../../design/Icon'
import { Station, Stations } from '../../../design/Stations'
import { errorText, useT } from '../../../i18n'
import { canInstall, check, code, restartWith, useRestart, wayOf } from '../../../state/code'
import { creator } from '../../../state/creator'
import { useRead } from '../../../state/useRead'
import source from '../../learning/Source.module.css'
import page from '../../page.module.css'
import { Panel } from '../../Page'
import approval from '../../talk/Approval.module.css'
import { shown } from '../../talk/visible'
import { useCreatorAct } from '../useCreatorAct'
import css from './Code.module.css'

const LOOK_MS = 1500

/** What is different in a file, line by line. */
function Difference({ id, file }: { id: string; file: ChangedFile }) {
  const t = useT()
  const { value, failed } = useRead((signal) => api.fileDifference(id, file.path, signal), `${id} ${file.path} ${file.mark}`)
  if (failed) return <p className={page.failed}>{errorText(t, failed)}</p>
  if (!value) return null
  return (
    <>
      <pre className={`${approval.lines} ${css.lines}`} tabIndex={0} aria-label={file.path}>
        {value.lines.map((line, i) => (
          <span key={i} data-kind={line.kind}>
            {{ same: '  ', gone: '− ', new: '+ ' }[line.kind]}
            {shown(line.text)}
            {'\n'}
          </span>
        ))}
      </pre>
      {value.hidden > 0 && <p className={page.muted}>{t.approval.hidden(value.hidden)}</p>}
    </>
  )
}

function File({ id, file, seen, onSeen }: { id: string; file: ChangedFile; seen: boolean; onSeen: () => void }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  const words = t.code.page
  const signs = file.signs.map((sign) => words.signs[sign]).join(', ')
  return (
    <li data-seen={seen || undefined}>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => {
          setOpen(!open)
          onSeen()
        }}
      >
        <Icon name="chevron" size={14} />
        <code>{file.path}</code>
        <small>
          {words.change[file.change]}, {words.parts[file.part].toLocaleLowerCase()}
        </small>
        <span className="reading">
          +{file.added} −{file.removed}
        </span>
      </button>
      {(file.close || signs) && (
        <p className={css.look}>
          <Icon name="warning" size={16} />
          <span>
            {file.close && words.close} {signs && `${words.stands(signs)}.`}
          </span>
        </p>
      )}
      {open && <Difference id={id} file={file} />}
    </li>
  )
}

function Checks({ checks }: { checks: readonly CodeCheck[] }) {
  const t = useT()
  const words = t.code.page
  return (
    <ul className={css.checks}>
      {checks.map((check) => {
        const outcome = check.passed ? 'passed' : 'failed'
        const about = [words.outcome[outcome], check.tests !== null && words.tests(check.tests), t.chat.seconds(Math.max(1, Math.round(check.seconds)))]
        return (
          <li key={check.name} data-outcome={outcome}>
            <strong>{words.names[check.name]}</strong> <small>{about.filter(Boolean).join(', ')}</small>
            {check.output && (
              <pre className={css.output} tabIndex={0} aria-label={words.names[check.name]}>
                {shown(check.output)}
              </pre>
            )}
          </li>
        )
      })}
    </ul>
  )
}

/** The end of a longer text, from the beginning of a line. */
const lastOf = (text: string, most: number) => (text.length <= most ? text : text.slice(-most).replace(/^.*\n/, ''))

/** What a program said last tells most. */
const toEnd = (element: HTMLElement | null) => {
  if (element) element.scrollTop = element.scrollHeight
}

const BROKEN: readonly CodeChange['trouble'][] = ['not_started', 'crashed']
const FAILED: readonly CodeChange['trouble'][] = [...BROKEN, 'not_possible']

function Trouble({ change }: { change: CodeChange }) {
  const t = useT()
  const navigate = useNavigate()
  const words = t.code.page
  if (!change.trouble) return null
  const why = words.trouble[change.trouble]
  const place = change.conversation_id
  return (
    <section className={`${css.trouble} glass`}>
      <h2>{t.code.states.trouble}</h2>
      <p>{why}</p>
      {/* Of a version that worked, what the server said is of no use. */}
      {change.said && FAILED.includes(change.trouble) && (
        <pre ref={toEnd} className={css.output} tabIndex={0} aria-label={words.said}>
          {shown(change.said)}
        </pre>
      )}
      {BROKEN.includes(change.trouble) && place && change.status === 'open' && (
        <Button
          icon="edit"
          onClick={() => {
            writeDraft(place, words.repairText(why, lastOf(change.said, 1500)))
            void navigate(`/c/${place}`)
          }}
        >
          {words.repair}
        </Button>
      )}
    </section>
  )
}

function Opened({ change, canRestart }: { change: CodeChange; canRestart: boolean }) {
  const t = useT()
  const navigate = useNavigate()
  const words = t.code.page
  const { busy, failed, act, change: asOwner, mode } = useCreatorAct(t.proposals.mode)
  const [seen, setSeen] = useState<ReadonlySet<string>>(new Set())
  const [asking, setAsking] = useState<'install' | 'drop' | null>(null)
  const leaving = useRestart((s) => s.leaving !== null)
  const way = wayOf(change)
  const moving = change.working || change.checking !== null
  const keyOf = (file: ChangedFile) => `${file.path} ${file.mark}`
  const unseen = change.files.filter((file) => !seen.has(keyOf(file))).length
  const passed = change.checks?.every((check) => check.passed) ?? false
  const installed = change.status === 'installed'
  const isOpen = change.status === 'open'
  /** While it is on trial, the bar on every page asks about it. */
  const canChange = isOpen && !change.on_trial
  const results = change.checking ?? change.checks
  return (
    <>
      <header className={source.head}>
        <Link to={pathOf('creator')}>
          <Icon name="chevron" size={16} />
          {words.back}
        </Link>
        <div>
          <Icon name="creator" />
          <h1 tabIndex={-1} className={css.title}>
            {change.wish}
          </h1>
        </div>
      </header>

      <Trouble change={change} />
      {canChange && change.outdated && !moving && (
        <section className={`${css.trouble} glass`}>
          <h2>{t.code.states.outdated}</h2>
          <Button icon="again" disabled={busy} onClick={() => void act(() => code.alter(api.refreshChange(change.id)))}>
            {words.refresh}
          </Button>
        </section>
      )}

      <Stations>
        <Station
          name={t.code.stations.written}
          state={change.working ? t.code.states.working : isOpen ? (change.files.length ? t.code.files(change.files.length) : t.code.states.empty) : ''}
          done={installed || change.files.length > 0}
        >
          <div className={page.actions}>
            {change.conversation_id && (
              <Button icon="conversations" onClick={() => void navigate(`/c/${change.conversation_id}`)}>
                {words.conversation}
              </Button>
            )}
          </div>
        </Station>
        <Station
          name={t.code.stations.tested}
          state={
            change.checking
              ? t.code.states.checking
              : installed || passed
                ? words.outcome.passed
                : change.checks
                  ? t.code.states.failed
                  : words.outcome.none
          }
          done={installed || passed}
        >
          {canChange && (
            <Button disabled={busy || moving || leaving || change.files.length === 0} onClick={() => void act(() => check(change.id))}>
              {words.check}
            </Button>
          )}
        </Station>
        <Station
          name={t.code.stations.on}
          state={
            leaving
              ? words.installing
              : installed
                ? words.installed(change.version ?? 0)
                : way === 'ready' || way === 'trial'
                  ? t.code.states[way]
                  : t.skills.notYet
          }
          done={installed || change.on_trial}
        >
          {canChange && (
            <div className={page.actions}>
              <Button icon="check" disabled={busy || leaving || !canRestart || !canInstall(change)} onClick={() => setAsking('install')}>
                {words.install}
              </Button>
              <Button quiet disabled={busy || leaving} onClick={() => setAsking('drop')}>
                {words.drop}
              </Button>
            </div>
          )}
        </Station>
      </Stations>
      {!canRestart && canChange && <p className={page.muted}>{t.code.noRestart}</p>}
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}

      {isOpen && (
        <Panel title={words.files}>
          <p className={page.muted}>{change.files.length > 0 ? words.filesHint : words.none}</p>
          <ul className={css.files}>
            {change.files.map((file) => (
              <File
                key={file.path}
                id={change.id}
                file={file}
                seen={seen.has(keyOf(file))}
                onSeen={() => setSeen(new Set([...seen, keyOf(file)]))}
              />
            ))}
          </ul>
        </Panel>
      )}
      {isOpen && change.files.length > 0 && (
        <Panel title={words.checks}>
          {change.checking && (
            <p className={page.muted} role="status">
              {words.checking}
            </p>
          )}
          {!results && <p className={page.muted}>{words.notYet}</p>}
          {results && results.length > 0 && <Checks checks={results} />}
          {results?.length === 0 && !change.checking && <p className={page.muted}>{words.onlyWords}</p>}
        </Panel>
      )}

      <Confirm
        open={asking === 'install'}
        title={words.installTitle}
        action={words.install}
        icon="check"
        onClose={() => setAsking(null)}
        onConfirm={() => {
          asOwner(() => restartWith(() => api.installChange(change.id, change.mark)))
          return Promise.resolve()
        }}
      >
        {unseen > 0 && (
          <p className={css.look}>
            <Icon name="warning" size={16} />
            <span>{words.unseen(unseen)}</span>
          </p>
        )}
        <p>{words.installText}</p>
        <p>{t.code.trialText}</p>
      </Confirm>
      <Confirm
        open={asking === 'drop'}
        title={words.dropTitle}
        action={words.drop}
        onClose={() => setAsking(null)}
        onConfirm={() => {
          asOwner(async () => {
            await code.alter(api.dropChange(change.id))
            say(words.dropped)
            await navigate(pathOf('creator'), { replace: true })
          })
          return Promise.resolve()
        }}
      >
        <p>{words.dropText}</p>
      </Confirm>
      {mode}
    </>
  )
}

/** A change to the program itself: everything that would be different, whether it has passed, and putting it in use. */
export function ChangePage() {
  const t = useT()
  const { id = '' } = useParams()
  creator.useLoaded()
  const { value, failed } = code.useLoaded()
  const change = value?.changes.find((one) => one.id === id)
  const moving = change !== undefined && (change.working || change.checking !== null)
  useEffect(() => {
    if (!moving) return
    const timer = window.setInterval(() => void code.load(), LOOK_MS)
    return () => window.clearInterval(timer)
  }, [moving])
  return (
    <div className={page.scroll}>
      <div className={page.page}>
        {failed && !value && <p role="alert">{errorText(t, failed)}</p>}
        {value && !change && (
          <>
            <h1 tabIndex={-1} className="visually-hidden">
              {t.code.title}
            </h1>
            <p>{t.code.page.missing}</p>
            <Link className={page.link} to={pathOf('creator')}>
              {t.code.page.back}
            </Link>
          </>
        )}
        {change && value && <Opened key={change.id} change={change} canRestart={value.can_restart} />}
      </div>
    </div>
  )
}
