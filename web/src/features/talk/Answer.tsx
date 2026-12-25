import { hasExtras } from '../../app/extras'
import { memo, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import type { ErrorCode, Message, ModelInfo, ModelOverview, Step } from '../../api/client'
import { answerAgain, pauseAnswer, send, useTalk, type Live } from '../../chat/talk'
import { Button, IconButton } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { useCopy } from '../../design/useCopy'
import { errorText, useT } from '../../i18n'
import { spent, useFormats } from '../../i18n/formats'
import { Markdown } from '../../markdown/Markdown'
import { findModel, modelName, nextModel, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import { useSaying } from '../../state/voice'
import { readAloud } from '../../voice/talking'
import { ChangeCard } from '../creator/code/ChangeCard'
import { Offers } from '../skills/Offer'
import { Approval } from './Approval'
import { useCitations, type Sources } from './Citations'
import { Elapsed } from './Elapsed'
import { RecallLine } from './Recall'
import { Changes, Plan, SaidMeanwhile, Steps } from './Steps'
import css from './thread.module.css'
import { Versions } from './Versions'

/** Failures that are solved in the model settings, not by trying again. */
const SETTINGS_HELP: readonly ErrorCode[] = [
  'no_key', 'bad_key', 'no_balance', 'no_models', 'model_missing', 'model_too_large', 'unreachable',
]

/** Failures that say nothing about the model, and refusals, which are not to be worked around. */
const KEEP_MODEL: readonly ErrorCode[] = ['interrupted', 'internal', 'filtered']

/** Offered after a failure. Only models on this computer, so nothing is sent elsewhere by a quick click. */
function alternative(models: ModelOverview | null, failed: Message, error: ErrorCode): ModelInfo | undefined {
  if (KEEP_MODEL.includes(error)) return undefined
  const id = `${failed.provider}/${failed.model}`
  const longest = findModel(models, id)?.context ?? 0
  return models?.providers
    .flatMap((p) => p.models)
    .find(
      (m) =>
        m.local &&
        !m.exceeds_memory &&
        m.id !== id &&
        (error !== 'no_vision' || m.vision) &&
        (error !== 'too_long' || m.context > longest),
    )
}

/** What the model thought before it answered: a moving glimpse while it thinks, afterwards folded away. */
function Reasoning({ text, live, took }: { text: string; live: Live | null; took: number | null }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  const thinking = live?.phase === 'thinking'
  if (!text && !thinking) return null
  return (
    <div className={css.reasoning}>
      <button type="button" className={css.thinking} aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="chevron" size={14} />
        {thinking ? (
          <>
            {t.chat.thinking} <span className="reading"><Elapsed since={live.since} /></span>
          </>
        ) : took ? (
          t.chat.thought(spent(t, Math.max(1000, took)))
        ) : (
          t.chat.thoughts
        )}
      </button>
      {open ? (
        <div className={css.thoughts}>
          <Markdown text={text} writing={thinking} />
        </div>
      ) : (
        thinking && (
          <div className={css.glimpse} aria-hidden="true">
            <p>{text.slice(-600)}</p>
          </div>
        )
      )}
    </div>
  )
}

/** What is happening before the first word, or instead of it. */
function Progress({ live, name }: { live: Live; name: string }) {
  const t = useT()
  const say = (text: string, since?: number, quick?: boolean) => (
    <p className={css.progress} data-quick={quick || undefined}>
      {text} {since !== undefined && <span className="reading"><Elapsed since={since} /></span>}
    </p>
  )
  if (live.stopping) return say(t.chat.stopping, undefined, true)
  if (!live.connected) return say(t.chat.lost, undefined, true)
  if (live.phase === 'retrying' && live.retry) {
    const { code, attempt, attempts } = live.retry
    const setback = code in t.chat.setback ? t.chat.setback[code as keyof typeof t.chat.setback] : ''
    return say(`${setback} ${t.chat.retrying(attempt, attempts)}`.trim(), undefined, true)
  }
  if (live.phase === 'paused') {
    return (
      <div className={css.noticeActions}>
        {say(t.steps.paused, undefined, true)}
        <Button icon="play" onClick={() => void pauseAnswer(false)}>
          {t.steps.resume}
        </Button>
      </div>
    )
  }
  if (live.resting) return say(t.steps.pausing, undefined, true)
  if (live.phase === 'loading') return say(t.chat.loadingModel(name), live.since)
  if (live.phase === 'waiting') return say(t.chat.waiting(name), live.since)
  if (live.phase === 'preparing') return say(t.steps.preparing, live.since)
  return null
}

type Part = { text: string } | { steps: Step[] } | { said: Step }

/** An answer in the order in which it came about: words, what was done after them, words again. */
function inParts(content: string, steps: readonly Step[]): Part[] {
  const parts: Part[] = []
  let from = 0
  for (const step of steps) {
    if (step.tool === 'said' && step.status === 'waiting') continue // Nobody has read it yet.
    const at = Math.min(Math.max(from, step.at), content.length)
    if (content.slice(from, at).trim()) parts.push({ text: content.slice(from, at) })
    from = at
    const last = parts.at(-1)
    if (step.tool === 'said') parts.push({ said: step })
    else if (last && 'steps' in last) last.steps.push(step)
    else parts.push({ steps: [step] })
  }
  if (content.slice(from).trim()) parts.push({ text: content.slice(from) })
  return parts
}

function Notice({ warn, children, actions }: { warn?: boolean; children: ReactNode; actions?: ReactNode }) {
  return (
    <div className={css.notice} data-warn={warn || undefined}>
      <p>
        {warn && <Icon name="warning" size={17} />}
        {children}
      </p>
      {actions && <div className={css.noticeActions}>{actions}</div>}
    </div>
  )
}

/** How the answer ended, if there is something to say about it, and what can be done. */
function Outcome({ message, last, models }: { message: Message; last: boolean; models: ModelOverview | null }) {
  const t = useT()
  const chosen = useSettings((s) => s.model)
  const quietly = (work: Promise<unknown>) => void work.catch(() => undefined) // Shown beside the message field.
  const notices: ReactNode[] = []
  if (message.status === 'failed') {
    const error = message.error ?? 'internal'
    const other = alternative(models, message, error)
    // Without a usable key, for example, the model on this computer is next anyway. Then its name says more.
    const same = other !== undefined && other.id === nextModel(models, chosen)?.id
    notices.push(
      <Notice
        key="failed"
        warn
        actions={
          last && (
            <>
              {!same && (
                <Button icon="again" onClick={() => quietly(answerAgain(message))}>
                  {t.chat.tryAgain}
                </Button>
              )}
              {other && (
                <Button icon="computer" onClick={() => quietly(answerAgain(message, { model: other.id, thinking: null }))}>
                  {t.chat.answerWith(other.label)}
                </Button>
              )}
              {SETTINGS_HELP.includes(error) && (
                <Link className={css.link} to="/settings#models">
                  {t.models.manage}
                </Link>
              )}
            </>
          )
        }
      >
        {errorText(t, error)}
      </Notice>,
    )
  }
  if (message.status === 'stopped') notices.push(<Notice key="stopped">{t.chat.stopped}</Notice>)
  if (message.status === 'complete' && message.finish === 'filtered') {
    notices.push(<Notice key="filtered" warn>{t.chat.filteredPart}</Notice>)
  }
  if (message.status === 'complete' && message.finish === 'length') {
    notices.push(
      <Notice
        key="length"
        actions={
          last && <Button onClick={() => quietly(send({ text: t.chat.goOnText, attachments: [] }))}>{t.chat.goOn}</Button>
        }
      >
        {t.chat.lengthLimit}
      </Notice>,
    )
  }
  if (message.halted) {
    notices.push(
      <Notice
        key="halted"
        actions={
          last && <Button onClick={() => quietly(send({ text: t.chat.goOnText, attachments: [] }))}>{t.chat.goOn}</Button>
        }
      >
        {t.steps.halted[message.halted]}
      </Notice>,
    )
  }
  if (message.absent.length > 0) {
    notices.push(<Notice key="absent" warn>{t.steps.absent(message.absent.join(', '))}</Notice>)
  }
  if (message.omitted > 0) notices.push(<Notice key="omitted">{t.chat.omitted(message.omitted)}</Notice>)
  if (message.trimmed) notices.push(<Notice key="trimmed">{t.chat.trimmed}</Notice>)
  return notices
}

/** Work in this many steps may come again. */
const MANY_STEPS = 5
/** Smaller models are not given the means to propose a skill. As in the server. */
const ENOUGH_CONTEXT = 16_000

const worthRepeating = ({ status, steps }: Message, model: ModelInfo | null): boolean =>
  status === 'complete' &&
  model?.tools === true &&
  model.context >= ENOUGH_CONTEXT &&
  steps.filter((step) => step.status === 'done' && step.tool !== 'said').length >= MANY_STEPS &&
  !steps.some((step) => step.tool === 'propose_skill')

/** What the assistant wrote, or is writing now. */
export const Answer = memo(function Answer({
  message,
  index,
  free,
  last,
  sources,
}: {
  message: Message
  index: string
  free: boolean
  last: boolean
  sources: Sources
}) {
  const t = useT()
  const f = useFormats()
  const [cite, source] = useCitations(sources)
  const [copied, copy] = useCopy()
  const live = useTalk((s) => (s.live?.id === message.id ? s.live : null))
  const read = useSaying((s) => s.about === message.id)
  const changeId = useTalk((s) => s.conversation?.change_id)
  const models = useServer((s) => s.models)
  const { content, reasoning, steps, plan } = live ?? message
  const parts = inParts(content, steps)
  const asking = live?.steps.find((step) => step.status === 'asking' && step.preview)
  const queued = live?.steps.filter((step) => step.tool === 'said' && step.status === 'waiting') ?? []
  const name = modelName(models, message.provider, message.model)
  const info = findModel(models, `${message.provider}/${message.model}`)
  const local = info?.local
  const { tokens } = message
  return (
    <article
      className={css.answer}
      data-index={index}
      data-message={message.id}
      data-running={live ? true : undefined}
      data-failed={message.status === 'failed' || undefined}
      aria-label={t.chat.answer}
      aria-busy={live ? true : undefined}
    >
      <h2 className="visually-hidden">{t.chat.answer}</h2>
      <span className={css.mark} aria-hidden="true" />
      {message.recalled && <RecallLine recalled={message.recalled} />}
      <Reasoning text={reasoning} live={live} took={live ? live.reasoningMs : message.reasoning_ms} />
      <Plan plan={plan} live={live !== null} />
      {parts.map((part, i) =>
        'text' in part ? (
          <div key={i} data-last-words={i === parts.length - 1 || undefined}>
            <Markdown text={part.text} writing={live !== null && i === parts.length - 1} cite={cite} />
          </div>
        ) : 'said' in part ? (
          <SaidMeanwhile key={i} step={part.said} />
        ) : (
          <Steps key={i} steps={part.steps} live={live !== null} />
        ),
      )}
      {source}
      {asking && <Approval key={asking.id} step={asking} />}
      {live ? <Progress live={live} name={name} /> : <Changes id={message.id} steps={steps} copy={!!changeId} />}
      {queued.map((step) => (
        <SaidMeanwhile key={step.id} step={step} />
      ))}
      {!live && steps.some((step) => step.tool === 'propose_skill') && <Offers steps={steps} />}
      {!live && last && changeId && <ChangeCard id={changeId} />}
      {!live && <Outcome message={message} last={last} models={models} />}
      {!live && (
        <footer className={css.actions} data-last={last || undefined}>
          {message.content && (
            <IconButton
              icon={copied === 'copied' ? 'check' : 'copy'}
              label={copied === 'copied' ? t.chat.copied : copied === 'failed' ? t.chat.copyFailed : t.chat.copy}
              onClick={() => copy(message.content)}
            />
          )}
          {message.content && (
            <IconButton icon={read ? 'stop' : 'voice'} label={read ? t.voice.endReading : t.voice.read} onClick={() => readAloud(message)} />
          )}
          {free && message.status !== 'failed' && (
            <IconButton icon="again" label={t.chat.again} onClick={() => void answerAgain(message).catch(() => undefined)} />
          )}
          {hasExtras() && last && free && worthRepeating(message, info) && (
            <IconButton
              icon="skills"
              label={t.skills.fromThis}
              onClick={() => void send({ text: t.skills.fromThisText, attachments: [] }).catch(() => undefined)}
            />
          )}
          <Versions message={message} index={index} disabled={!free} />
          <span
            className={css.about}
            title={tokens?.input && tokens.output ? t.chat.tokens(f.number(tokens.input), f.number(tokens.output)) : undefined}
          >
            {local !== undefined && <Icon name={local ? 'computer' : 'cloud'} size={15} />}
            {name}
          </span>
          <span className={css.about}>{f.moment(message.finished_at ?? message.created_at)}</span>
        </footer>
      )}
    </article>
  )
})
