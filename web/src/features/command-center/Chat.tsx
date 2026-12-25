import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, codeOf, type Phase, type ServerStatus, type Usage } from '../../api/client'
import { pathOf } from '../../app/destinations'
import { say } from '../../app/ui'
import { refreshActivity, useActivity } from '../../chat/activity'
import { IconButton } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { spent, useFormats } from '../../i18n/formats'
import { adoptPastStep, pastSteps } from '../../state/deeds'
import { connect, modelName, noteFailure, useServer } from '../../state/server'
import { Panel } from '../Page'
import css from '../page.module.css'
import history from '../security/Security.module.css'
import { PlanList, stepName, StepRow } from '../talk/Steps'
import { shown } from '../talk/visible'
import own from './CommandCenter.module.css'

interface Facts {
  usage: Usage | null
  status: ServerStatus | null
}

/** Token use and the server's own numbers. Loaded again whenever an answer begins or ends. */
export function useServerFacts(): Facts {
  const [facts, setFacts] = useState<Facts>({ usage: null, status: null })
  const online = useServer((s) => s.online)
  const running = useActivity((s) => s.runs.map((run) => run.id).join())
  useEffect(() => {
    if (!online) return
    let current = true
    Promise.all([api.usage(), api.status()]).then(
      ([usage, status]) => current && setFacts({ usage, status }),
      (error: unknown) => noteFailure(codeOf(error)),
    )
    return () => {
      current = false
    }
  }, [online, running])
  return online === false ? { usage: null, status: null } : facts
}

/** Every answer being written, wherever it is, with its plan and the step that goes on. */
export function Activity({ now }: { now: number }) {
  const t = useT()
  const names: Partial<Record<Phase, string>> = {
    thinking: t.states.thinking,
    writing: t.states.answering,
    preparing: t.states.planning,
    acting: t.states.executing,
    asking: t.steps.asking,
    paused: t.steps.paused,
  }
  const runs = useActivity((s) => s.runs)
  const models = useServer((s) => s.models)
  const stop = (id: string) =>
    api.stop(id).then(
      () => refreshActivity(),
      (error: unknown) => say(errorText(t, noteFailure(codeOf(error)))),
    )
  return (
    <Panel title={t.center.answers}>
      {runs.length === 0 ? (
        <p className={css.muted}>{t.center.answersNone}</p>
      ) : (
        <ul className={own.runs}>
          {runs.map((run) => (
            <li key={run.id}>
              <div>
                <Link to={`/c/${run.conversation_id}`}>{run.title}</Link>
                <span className="reading">{spent(t, now - run.started_at)}</span>
                <IconButton icon="stop" label={`${t.chat.stop}: ${run.title}`} onClick={() => void stop(run.id)} />
              </div>
              <p className={css.muted}>
                {modelName(models, run.model.slice(0, run.model.indexOf('/')), run.model.slice(run.model.indexOf('/') + 1))}, {names[run.phase] ?? t.states.processing}
              </p>
              {run.step && (
                <p className={own.step}>
                  {stepName(t, run.step)} <span>{shown(run.step.about)}</span>
                </p>
              )}
              {run.plan.length > 0 && <PlanList plan={run.plan} />}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

/** The latest things that were done, and whether the check afterwards agreed. */
export function LatestSteps() {
  const t = useT()
  const f = useFormats()
  const { items } = pastSteps.use()
  const online = useServer((s) => s.online)
  const running = useActivity((s) => s.runs.map((run) => `${run.id} ${run.step?.id}`).join())
  useEffect(() => {
    if (online !== false) void pastSteps.load()
  }, [online, running])
  return (
    <Panel title={t.center.steps}>
      {!items ? null : items.length === 0 ? (
        <p className={css.muted}>{t.security.historyNone}</p>
      ) : (
        <>
          <ol className={history.history}>
            {items.slice(0, 6).map(({ step }) => (
              <StepRow key={step.id} step={step} onChanged={adoptPastStep}>
                <small>
                  {f.moment(step.began_at)}
                  {step.checked === true && `, ${t.steps.checked}`}
                </small>
              </StepRow>
            ))}
          </ol>
          <Link className={css.link} to={pathOf('security')}>
            {t.center.allSteps}
          </Link>
        </>
      )}
    </Panel>
  )
}

/** Only what the providers counted themselves. */
export function TokenUse({ usage }: { usage: Usage | null }) {
  const t = useT()
  const f = useFormats()
  const models = useServer((s) => s.models)
  const rows = usage?.models ?? []
  const uncounted = rows.reduce((sum, row) => sum + row.uncounted, 0)
  return (
    <Panel title={t.center.usage}>
      {!usage ? (
        <p className={css.muted}>{t.center.unknown}</p>
      ) : rows.length === 0 ? (
        <p className={css.muted}>{t.center.usageNone}</p>
      ) : (
        <div className={own.tableWrap}>
          <table className={`${own.table} ${own.numbers}`}>
            <thead>
              <tr>
                <th scope="col">{t.center.model}</th>
                <th scope="col">{t.center.requests}</th>
                <th scope="col">{t.center.read}</th>
                <th scope="col">{t.center.written}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={`${row.provider}/${row.model}`}>
                  <th scope="row">{modelName(models, row.provider, row.model)}</th>
                  <td className="reading">{f.number(row.requests)}</td>
                  <td>
                    <span className="reading">{f.number(row.input)}</span>
                    {row.cached > 0 && <small>{t.center.fromCache(f.number(row.cached))}</small>}
                  </td>
                  <td className="reading">{f.number(row.output)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {uncounted > 0 && <p className={own.footnote}>{t.center.uncounted(uncounted)}</p>}
    </Panel>
  )
}

export function Problems({ usage }: { usage: Usage | null }) {
  const t = useT()
  const f = useFormats()
  const models = useServer((s) => s.models)
  return (
    <Panel title={t.center.problems}>
      {!usage ? (
        <p className={css.muted}>{t.center.unknown}</p>
      ) : usage.failures.length === 0 ? (
        <p className={css.muted}>{t.center.problemsNone}</p>
      ) : (
        <ul className={own.problems}>
          {usage.failures.map((failure) => {
            const where = `${f.moment(failure.at)}, ${modelName(models, failure.provider, failure.model)}`
            return (
              <li key={`${failure.at}-${failure.conversation_id}`}>
                <p>{errorText(t, failure.code)}</p>
                {failure.conversation_id ? <Link to={`/c/${failure.conversation_id}`}>{where}</Link> : <span>{where}</span>}
              </li>
            )
          })}
        </ul>
      )}
    </Panel>
  )
}

/** Whether the services that run the models answer. */
export function Connections() {
  const t = useT()
  const models = useServer((s) => s.models)
  useEffect(() => void connect(), [])
  return (
    <Panel title={t.center.models}>
      {!models ? (
        <p className={css.muted}>{t.center.unknown}</p>
      ) : (
        <ul className={own.connections}>
          {models.providers.map((provider) => (
            <li key={provider.id}>
              <span>{provider.label}</span>
              {provider.error ? (
                <p>{errorText(t, provider.error)}</p>
              ) : (
                <span>
                  {t.models.works}. {t.models.count(provider.models.length)}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {models?.providers.some((p) => p.error) && (
        <Link className={own.setUp} to="/settings#models">
          {t.models.manage}
        </Link>
      )}
    </Panel>
  )
}

export function ServerFacts({ status, now }: { status: ServerStatus | null; now: number }) {
  const t = useT()
  const f = useFormats()
  const online = useServer((s) => s.online)
  const facts = status && [
    [t.center.uptime, spentLong(now - status.started_at)],
    [t.center.version, status.version],
    [t.center.conversations, f.number(status.conversations)],
    [t.center.stored, f.size(status.database_bytes + status.file_bytes)],
  ]
  return (
    <Panel title={t.center.server}>
      {online === false ? (
        <p>{t.errors.offline}</p>
      ) : !facts ? (
        <p className={css.muted}>{t.center.unknown}</p>
      ) : (
        <dl className={css.facts}>
          {facts.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </Panel>
  )
}

/** Hours, minutes and seconds, as on a clock. */
export function spentLong(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000))
  const two = (n: number) => String(n).padStart(2, '0')
  const hours = Math.floor(s / 3600)
  return `${hours ? `${hours}:` : ''}${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`
}
