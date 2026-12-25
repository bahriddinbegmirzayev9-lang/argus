import { Link } from 'react-router'
import { api, type Source } from '../../api/client'
import { Button, IconButton } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { sources, useLearning, watchWork } from '../../state/learning'
import { dismiss, useTeaching } from '../../state/teaching'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { Progress } from './Coverage'
import strip from './Coverage.module.css'
import { KIND_ICONS, stageText } from './facts'
import css from './Learning.module.css'
import { sourcePath } from './places'

/** What Argus reads and studies now, and what is still on its way to it. */
export function Ongoing({ all }: { all: readonly Source[] }) {
  const t = useT()
  const works = useLearning((s) => s.works)
  const arriving = useTeaching((s) => s.arriving).filter((one) => one.error === null)
  const { failed, act } = useAct()
  const running = works.flatMap(({ source_id, work }) => {
    const source = all.find((one) => one.id === source_id)
    return source ? [{ source, work }] : []
  })
  if (running.length + arriving.length === 0) return null
  const stop = (id: string) =>
    act(async () => {
      await sources.alter(api.stopSource(id))
      void watchWork()
    })
  return (
    <section className={`${css.ongoing} glass`}>
      <h2>{t.learning.now}</h2>
      <ul>
        {arriving.map(({ key, name }) => (
          <li key={key}>
            <Icon name="upload" size={18} />
            <div>
              <strong>{name}</strong>
              <small>{t.learning.stages.sending}</small>
            </div>
          </li>
        ))}
        {running.map(({ source, work }) => (
          <li key={source.id}>
            <Icon name={KIND_ICONS[source.kind]} size={18} />
            <div>
              <strong>{source.name}</strong>
              <small>{stageText(t, work)}</small>
              <span className={strip.strip} aria-hidden="true">
                <Progress work={work} />
              </span>
            </div>
            <IconButton icon="stop" label={t.learning.stopWork(source.name)} onClick={() => void stop(source.id)} />
          </li>
        ))}
      </ul>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </section>
  )
}

function Unread({ source }: { source: Source }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const { state, error } = source.reading
  const again = () =>
    act(async () => {
      await sources.alter(api.readSource(source.id))
      void watchWork()
    })
  return (
    <li>
      <Icon name={KIND_ICONS[source.kind]} size={18} />
      <div>
        <strong>{source.name}</strong>
        <small>{state === 'stopped' ? t.learning.neverRead : errorText(t, failed ?? error ?? 'internal')}</small>
      </div>
      <Button quiet icon="again" disabled={busy} onClick={() => void again()}>
        {t.learning.tryAgain}
      </Button>
      <IconButton
        icon="trash"
        label={`${t.learning.remove}: ${source.name}`}
        disabled={busy}
        onClick={() => void act(() => sources.alter(api.removeSource(source.id)))}
      />
    </li>
  )
}

/** What the user brought, although it is there already. */
export function Known({ all }: { all: readonly Source[] }) {
  const t = useT()
  const known = useTeaching((s) => s.arriving).filter((one) => one.error === 'source_known')
  if (known.length === 0) return null
  return (
    <section className={`${css.ongoing} glass`} role="status">
      <h2>{t.learning.there}</h2>
      <ul>
        {known.map(({ key, name, detail }) => {
          const source = all.find((one) => one.id === detail)
          return (
            <li key={key}>
              <Icon name={source ? KIND_ICONS[source.kind] : 'learning'} size={18} />
              <div>
                {source ? <Link to={sourcePath(source.id)}>{source.name}</Link> : <strong>{name}</strong>}
                {source && source.name !== name && <small>{t.learning.broughtAs(name)}</small>}
              </div>
              <IconButton icon="close" label={`${t.shell.close}: ${name}`} onClick={() => dismiss(key)} />
            </li>
          )
        })}
      </ul>
    </section>
  )
}

/** What the user brought, but Argus could not read. It says so, and why. */
export function Troubles({ unread }: { unread: readonly Source[] }) {
  const t = useT()
  const refused = useTeaching((s) => s.arriving).filter((one) => one.error !== null && one.error !== 'source_known')
  if (unread.length + refused.length === 0) return null
  return (
    <section className={`${css.ongoing} ${css.troubles} glass`}>
      <h2>{t.learning.trouble}</h2>
      <ul>
        {refused.map(({ key, name, error }) => (
          <li key={key}>
            <Icon name="warning" size={18} />
            <div>
              <strong>{name}</strong>
              <small role="alert">{errorText(t, error ?? 'internal')}</small>
            </div>
            <IconButton icon="close" label={`${t.shell.close}: ${name}`} onClick={() => dismiss(key)} />
          </li>
        ))}
        {unread.map((source) => (
          <Unread key={source.id} source={source} />
        ))}
      </ul>
    </section>
  )
}
