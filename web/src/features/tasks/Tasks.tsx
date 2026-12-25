import { useEffect } from 'react'
import { Link } from 'react-router'
import { api, type AgentTask } from '../../api/client'
import { refreshActivity, useActivity } from '../../chat/activity'
import { Button } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { spent, useFormats } from '../../i18n/formats'
import { tasks } from '../../state/deeds'
import { useServer } from '../../state/server'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { Page, Panel } from '../Page'
import { Elapsed } from '../talk/Elapsed'
import { PlanList, stepName } from '../talk/Steps'
import { shown } from '../talk/visible'
import css from './Tasks.module.css'

/** One thing that was asked for, and what was done for it. */
function Task({ task }: { task: AgentTask }) {
  const t = useT()
  const f = useFormats()
  const { busy, failed, act } = useAct()
  const { id, conversation, status, phase, current, changes } = task
  const running = status === 'running'
  const after = (work: Promise<unknown>) =>
    act(async () => {
      await work
      await Promise.all([tasks.load(), refreshActivity()])
    })
  const steps = [t.steps.count(task.steps), task.failed > 0 && t.steps.failures(task.failed)]
  const facts = [steps.filter(Boolean).join(', '), task.checked > 0 && t.tasks.confirmed(task.confirmed, task.checked)]
  return (
    <li className={css.task} data-status={status}>
      <span className={css.mark} aria-hidden="true" />
      <div className={css.head}>
        <h2>
          <Link to={`/c/${conversation.id}?m=${id}`}>{task.question || conversation.title}</Link>
        </h2>
        <p className={page.muted}>
          {phase === 'asking' ? t.steps.asking : phase === 'paused' ? t.steps.paused : t.tasks.status[status]}
          {', '}
          {running ? <span className="reading"><Elapsed since={task.began_at} /></span> : f.moment(task.began_at)}
          {!running && task.ended_at !== null && ` (${spent(t, Math.max(1000, task.ended_at - task.began_at))})`}
        </p>
      </div>
      {current && (
        <p className={css.current}>
          {stepName(t, current)} <span>{shown(current.about)}</span>
        </p>
      )}
      {task.plan.length > 0 && <PlanList plan={task.plan} />}
      <p className={page.muted}>{facts.filter(Boolean).join('. ')}</p>
      {task.halted && <p className={page.muted}>{t.steps.halted[task.halted]}</p>}
      {task.error && <p className={page.failed}>{errorText(t, task.error)}</p>}
      {changes.length > 0 && (
        <ul className={css.changes} aria-label={t.steps.changes}>
          {changes.map((thing, i) => (
            <li key={i} title={thing.address ?? undefined}>
              <span>{thing.change && t.steps.change[thing.change]}</span> {shown(thing.name)}
            </li>
          ))}
        </ul>
      )}
      {running ? (
        <div className={page.actions}>
          {phase === 'asking' && (
            <Link className={page.link} to={`/c/${conversation.id}`}>
              {t.approval.title}
            </Link>
          )}
          <Button icon={phase === 'paused' ? 'play' : 'pause'} disabled={busy} onClick={() => void after(phase === 'paused' ? api.resume(id) : api.pause(id))}>
            {phase === 'paused' ? t.steps.resume : t.steps.pause}
          </Button>
          <Button icon="stop" disabled={busy} onClick={() => void after(api.stop(id))}>
            {t.shell.stop}
          </Button>
        </div>
      ) : (
        changes.length > 0 && (
          <Button quiet icon="undo" disabled={busy} onClick={() => void after(api.undoTask(id))}>
            {t.steps.undoAll}
          </Button>
        )
      )}
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </li>
  )
}

/** Every answer for which more was done than writing. */
export function TasksPage() {
  const t = useT()
  const { items, next, failed } = tasks.use()
  const online = useServer((s) => s.online)
  /** Changes whenever something about a running answer does. */
  const runs = useActivity((s) => s.runs)
  useEffect(() => {
    if (online !== false) void tasks.load()
  }, [online, runs])
  return (
    <Page title={t.nav.tasks} lead={t.tasks.lead}>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      {items?.length === 0 && (
        <Panel>
          <p>{t.tasks.none}</p>
        </Panel>
      )}
      {items && items.length > 0 && (
        <ol className={css.tasks}>
          {items.map((task) => (
            <Task key={task.id} task={task} />
          ))}
        </ol>
      )}
      {next && (
        <div>
          <Button onClick={() => void tasks.loadOlder()}>{t.tasks.older}</Button>
        </div>
      )}
    </Page>
  )
}
