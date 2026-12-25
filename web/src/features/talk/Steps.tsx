import { useEffect, useId, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { api, type PlanItem, type Step, type StepDetails, type Touched } from '../../api/client'
import { pathOf } from '../../app/destinations'
import { adoptStep } from '../../chat/talk'
import { Button, IconButton } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT, type Dictionary } from '../../i18n'
import { useAct } from '../../state/useAct'
import { sourcePath } from '../learning/places'
import { memoryPath } from '../memory/path'
import { skillPath } from '../skills/paths'
import { Elapsed } from './Elapsed'
import css from './Steps.module.css'
import thread from './thread.module.css'
import { shown } from './visible'

/** What a step does, in a few words. */
export const stepName = (t: Dictionary, step: Step): string =>
  step.tool === null || step.tool === 'said' ? t.steps.unknown : t.steps.names[step.tool]

const OPEN: readonly Step['status'][] = ['waiting', 'asking', 'running']
export const isOpen = (step: Step) => OPEN.includes(step.status)

/** What became of a step, if that is not what everybody expects. */
function outcomeOf(t: Dictionary, step: Step): string[] {
  const words: string[] = []
  if (step.status === 'refused' && step.reasons.includes('said')) words.push(t.steps.saidFirst)
  else if (step.status === 'refused' && step.reasons.includes('repeated')) words.push(t.steps.doneBefore)
  else if (step.status === 'refused' || step.status === 'stopped') words.push(t.steps.status[step.status])
  if (step.status === 'failed') words.push(step.error ? errorText(t, step.error) : t.steps.status.failed)
  if (step.checked === false && step.status === 'done') words.push(t.steps.unchecked)
  // It had a reason to ask, and nobody has decided about it.
  if (step.status === 'done' && step.reasons.length > 0 && step.decision === null) words.push(t.steps.notAsked)
  if (step.undo === 'done') words.push(t.steps.undone)
  return words
}

/** Something that a step was about. It opens where that makes sense. */
function Thing({ thing }: { thing: Touched }) {
  const { kind, id, name, address } = thing
  if (kind === 'page' && address) {
    return (
      <a href={address} target="_blank" rel="noopener noreferrer">
        {name}
      </a>
    )
  }
  if (id && kind === 'conversation') return <Link to={`/c/${id}`}>{name}</Link>
  if (id && kind === 'source') return <Link to={sourcePath(id)}>{name}</Link>
  if (id && kind === 'memory') return <Link to={memoryPath(id)}>{name}</Link>
  if (id && kind === 'skill') return <Link to={skillPath(id)}>{name}</Link>
  return <span title={address ?? undefined}>{name}</span>
}

/** Exactly what a model asked for, and what it was told. */
function Details({ step }: { step: Step }) {
  const t = useT()
  const [found, setFound] = useState<StepDetails | null>(null)
  const { failed, act } = useAct()
  const { id, status, undo } = step
  useEffect(() => {
    const leaving = new AbortController()
    void act(async () => {
      const details = await api.step(id, leaving.signal).catch((error: unknown) => {
        if (leaving.signal.aborted) return null
        throw error
      })
      if (details) setFound(details)
    })
    return () => leaving.abort()
  }, [act, id, status, undo])
  if (failed) return <p className={css.failed}>{errorText(t, failed)}</p>
  if (!found) return null
  return (
    <div className={css.details}>
      {step.touched.length > 0 && (
        <ul>
          {step.touched.map((thing, i) => (
            <li key={i}>
              <Thing thing={thing} />
            </li>
          ))}
        </ul>
      )}
      <h4>{t.steps.asked}</h4>
      <pre tabIndex={0}>{shown(asLines(found.arguments))}</pre>
      {found.result && (
        <>
          <h4>{t.steps.told}</h4>
          <pre tabIndex={0}>{shown(withoutMark(found.result))}</pre>
        </>
      )}
    </div>
  )
}

/** Arguments are JSON. Long texts in them are easier to read with real line breaks. */
function asLines(text: string): string {
  try {
    const values = Object.entries(JSON.parse(text) as Record<string, unknown>)
    return values
      .filter(([, value]) => value !== null)
      .map(([name, value]) => `${name}: ${typeof value === 'string' ? value : JSON.stringify(value, null, 2)}`)
      .join('\n')
  } catch {
    return text
  }
}

/** The mark around material is for models. */
const withoutMark = (text: string) => text.replace(/^<result id="\w+">\n/, '').replace(/\n<\/result id="\w+">/, '')

export function StepRow({
  step,
  onChanged = adoptStep,
  children,
}: {
  step: Step
  /** Shows it as it is after its effect was taken back. */
  onChanged?: (step: Step) => void
  children?: ReactNode
}) {
  const t = useT()
  const [open, setOpen] = useState(false)
  const { busy, failed, act } = useAct()
  const running = step.status === 'running'
  const words = outcomeOf(t, step)
  const label = `${stepName(t, step)}: ${step.about}`
  return (
    <li className={css.step} data-status={step.status} data-undone={step.undo === 'done' || undefined}>
      <span className={css.mark} aria-hidden="true" />
      <div className={css.line}>
        <button type="button" aria-expanded={open} disabled={isOpen(step)} onClick={() => setOpen(!open)}>
          <span className={css.name}>{stepName(t, step)}</span>{' '}
          <span className={css.about}>{shown(step.about)}</span>
        </button>
        {running && <span className={`reading ${css.time}`}><Elapsed since={step.began_at} /></span>}
        {step.undo === 'possible' && !isOpen(step) && (
          <IconButton
            icon="undo"
            label={`${t.steps.undo}: ${label}`}
            disabled={busy}
            onClick={() => void act(async () => onChanged(await api.undoStep(step.id)))}
          />
        )}
      </div>
      {words.length > 0 && <p className={css.outcome}>{words.join(', ')}</p>}
      {children}
      {failed && (
        <p role="alert" className={css.failed}>
          {errorText(t, failed)}
        </p>
      )}
      {open && <Details step={step} />}
    </li>
  )
}

/** Steps that were done without a word between them. Afterwards they fold into one line. */
export function Steps({ steps, live }: { steps: readonly Step[]; live: boolean }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  const folds = !live && steps.length > 1
  const failures = steps.filter((step) => step.status === 'failed').length
  const about = [t.steps.count(steps.length), failures > 0 && t.steps.failures(failures)].filter(Boolean).join(', ')
  return (
    <div className={css.steps}>
      {folds && (
        <button type="button" className={thread.thinking} aria-expanded={open} onClick={() => setOpen(!open)}>
          <Icon name="chevron" size={14} />
          <span>{about}</span>
        </button>
      )}
      {(!folds || open) && (
        <ol aria-label={t.steps.title}>
          {steps.map((step) => (
            <StepRow key={step.id} step={step} />
          ))}
        </ol>
      )}
    </div>
  )
}

/** Words that the user has added while the assistant was working. */
export function SaidMeanwhile({ step }: { step: Step }) {
  const t = useT()
  const waiting = step.status === 'waiting'
  return (
    <div className={css.said} data-waiting={waiting || undefined}>
      <span className={css.mark} aria-hidden="true" />
      <p>
        <span className="visually-hidden">{t.steps.said}: </span>
        {step.about}
      </p>
      {waiting && <small>{t.steps.queued}</small>}
    </div>
  )
}

/** How the assistant goes about a longer task. It stays in sight while the task goes on. */
export function Plan({ plan, live }: { plan: readonly PlanItem[]; live: boolean }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  const id = useId()
  if (plan.length === 0) return null
  const wanted = plan.filter((item) => item.state !== 'dropped')
  const title = `${t.steps.plan}. ${t.steps.planDone(wanted.filter((item) => item.state === 'done').length, wanted.length)}`
  const unfolded = live || open
  return (
    <section className={css.plan} aria-labelledby={id}>
      {live ? (
        <h3 id={id}>{title}</h3>
      ) : (
        <button type="button" id={id} className={thread.thinking} aria-expanded={open} onClick={() => setOpen(!open)}>
          <Icon name="chevron" size={14} />
          <span>{title}</span>
        </button>
      )}
      {unfolded && <PlanList plan={plan} />}
    </section>
  )
}

export function PlanList({ plan }: { plan: readonly PlanItem[] }) {
  const t = useT()
  return (
    <ol className={css.items}>
      {plan.map((item, i) => (
        <li key={i} data-state={item.state} aria-current={item.state === 'doing' ? 'step' : undefined}>
          {item.text} <span className="visually-hidden">({t.steps.states[item.state]})</span>
        </li>
      ))}
    </ol>
  )
}

interface Changed {
  step: Step
  thing: Touched
  /** Which of the files that the step has left it is. */
  number: number
}

interface ChangesProps {
  id: string
  steps: readonly Step[]
  /** Whether these are files of the copy in which Argus changes its own program. */
  copy: boolean
  children?: ReactNode
}

/** The files as they were left: of each only the last thing that happened to it. */
function changedBy(steps: readonly Step[]): Changed[] {
  const found = new Map<string, Changed>()
  for (const step of steps) {
    if (step.undo === 'done') continue
    let number = 0
    for (const thing of step.touched) {
      if (thing.kind !== 'file' || thing.change === null) continue
      const before = found.get(thing.name)
      const change = before?.thing.change === 'made' && thing.change === 'changed' ? 'made' : thing.change
      found.set(thing.name, { step, thing: { ...thing, change }, number: thing.change === 'deleted' ? -1 : number })
      if (thing.change !== 'deleted') number += 1
    }
  }
  return [...found.values()]
}

/** What an answer has changed on this computer. All of it can be taken back at once. */
export function Changes({ id, steps, copy, children }: ChangesProps) {
  const t = useT()
  const title = copy ? t.steps.copyChanges : t.steps.changes
  const { busy, failed, act } = useAct()
  const changed = changedBy(steps)
  if (changed.length === 0) return null
  return (
    <section className={css.changes} aria-label={title}>
      <h3>{title}</h3>
      <ul>
        {changed.map(({ step, thing, number }) => (
          <li key={thing.name}>
            <span>{thing.change && t.steps.change[thing.change]}</span>{' '}
            {number >= 0 ? (
              <a href={api.stepFileUrl(step.id, number)} download title={`${t.steps.save(thing.name)}\n${thing.address ?? ''}`}>
                {shown(thing.name)}
              </a>
            ) : (
              <span title={thing.address ?? undefined}>{shown(thing.name)}</span>
            )}
          </li>
        ))}
      </ul>
      {steps.some((step) => step.undo === 'possible') && (
        <Button quiet icon="undo" disabled={busy} onClick={() => void act(async () => (await api.undoTask(id)).forEach(adoptStep))}>
          {t.steps.undoAll}
        </Button>
      )}
      {children}
      {failed && (
        <p role="alert" className={css.failed}>
          {errorText(t, failed)} <Link to={pathOf('tasks')}>{t.nav.tasks}</Link>
        </p>
      )}
    </section>
  )
}
