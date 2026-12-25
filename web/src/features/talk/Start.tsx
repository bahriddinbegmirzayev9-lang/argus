import { AnimatePresence, motion } from 'motion/react'
import { useEffect, type ReactNode } from 'react'
import { Link } from 'react-router'
import { START } from '../../app/product'
import { useActivity } from '../../chat/activity'
import { listRecent, useLibrary } from '../../chat/library'
import { Button } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { detailText, errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { useAssistant } from '../../state/assistant'
import { nextModel, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import css from './Talk.module.css'

/** Who will answer, or what is missing before anyone can. */
function Readiness() {
  const t = useT()
  const { online, models } = useServer()
  const chosen = useSettings((s) => s.model)
  const next = nextModel(models, chosen)
  const settings = (
    <Link className={css.link} to="/settings#models">
      {t.home.setUp}
    </Link>
  )
  if (online === false) {
    return (
      <>
        <p>{errorText(t, 'offline')}</p>
        <p className={css.command}>
          {t.home.startServer} <code>{START}</code>
        </p>
      </>
    )
  }
  if (!models) return null
  if (!next) {
    return (
      <p>
        {errorText(t, chosen ? 'model_missing' : 'no_models')} {settings}
      </p>
    )
  }
  const noKey = models.providers.some((p) => p.id === 'deepseek' && p.error === 'no_key')
  return (
    <>
      <p>{next.local ? t.home.readyLocal(next.label) : t.home.ready(next.label)}</p>
      {/* Someone who has chosen a model knows what they want. */}
      {noKey && !chosen && (
        <p>
          {t.home.addKey} {settings}
        </p>
      )}
    </>
  )
}

export function StartStatus() {
  const t = useT()
  const { state, preview, detail, dispatch, setPreview } = useAssistant()
  const title = preview ? t.home.preview(t.states[preview]) : state === 'idle' ? t.home.hello : t.states[state]
  let text: ReactNode = <Readiness />
  if (preview) text = <p>{t.home.previewHint}</p>
  else if (state !== 'idle') text = detail && <p>{detailText(t, detail)}</p>
  return (
    <div className={css.status}>
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.div
          key={title}
          initial={{ opacity: 0, y: 8, filter: 'blur(6px)' }}
          animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
          exit={{ opacity: 0, filter: 'blur(6px)' }}
          transition={{ duration: 0.35 }}
        >
          <h1 tabIndex={-1}>{title}</h1>
          <div role="status">{text}</div>
        </motion.div>
      </AnimatePresence>
      {preview && <Button onClick={() => setPreview(null)}>{t.home.endPreview}</Button>}
      {!preview && state === 'error' && <Button onClick={() => dispatch({ type: 'STOP' })}>{t.shell.close}</Button>}
    </div>
  )
}

export function Recent() {
  const t = useT()
  const f = useFormats()
  const recent = useLibrary((s) => s.recent)
  const online = useServer((s) => s.online)
  const ready = useActivity((s) => s.ready)
  const runs = useActivity((s) => s.runs)
  useEffect(() => {
    if (online) void listRecent()
  }, [online, ready])
  return (
    <nav aria-label={t.home.recent} className={css.recent}>
      {recent.map((item) => (
        <Link key={item.id} to={`/c/${item.id}`}>
          <span>{item.title}</span>
          <small>
            {runs.some((run) => run.conversation_id === item.id) ? (
              <>
                <i className={css.lit} aria-hidden="true" />
                {t.states.answering}
              </>
            ) : (
              f.moment(item.updated_at)
            )}
          </small>
        </Link>
      ))}
      {recent.length > 0 && (
        <Link to="/conversations" className={css.all} aria-label={t.nav.conversations} title={t.nav.conversations}>
          <Icon name="chevron" size={18} />
        </Link>
      )}
    </nav>
  )
}
