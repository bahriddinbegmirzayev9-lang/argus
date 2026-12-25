import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router'
import { api, codeOf, type ErrorCode, type ProviderCheck, type ProviderInfo, type ServerStatus } from '../../api/client'
import { ADD_KEY } from '../../app/product'
import { Button } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { connect, noteFailure, useServer } from '../../state/server'
import page from '../page.module.css'
import { Panel } from '../Page'
import { ModelPicker } from '../talk/ModelPicker'
import css from './Models.module.css'

const KEYS = 'https://platform.deepseek.com/api_keys'

function Provider({ provider }: { provider: ProviderInfo }) {
  const t = useT()
  const [checking, setChecking] = useState(false)
  const [checked, setChecked] = useState<ProviderCheck | null>(null)
  const [failed, setFailed] = useState<ErrorCode | null>(null)
  const check = async () => {
    setChecking(true)
    setFailed(null)
    try {
      setChecked(await api.checkProvider(provider.id))
      await connect()
    } catch (error) {
      setFailed(noteFailure(codeOf(error)))
    } finally {
      setChecking(false)
    }
  }
  const error = failed ?? provider.error
  const balance = checked?.balance?.map(({ total, currency }) => t.models.balance(`${total} ${currency}`)).join(', ')
  return (
    <div className={page.row}>
      <div>
        <h3 className={css.provider} data-ok={!error || undefined}>
          {provider.label}
        </h3>
        <p className={page.muted} role="status">
          {error ? errorText(t, error) : [t.models.works, t.models.count(provider.models.length), balance].filter(Boolean).join('. ')}
        </p>
        {/* The names are those of Argus. What the models really are stands here. */}
        {provider.models.length > 0 && (
          <ul className={page.muted}>
            {provider.models.map((model) => (
              <li key={model.id}>
                {model.label}: {model.origin}
              </li>
            ))}
          </ul>
        )}
      </div>
      <Button onClick={() => void check()} disabled={checking}>
        {checking ? t.models.checking : t.models.check}
      </Button>
    </div>
  )
}

/** Which models there are, which one answers, and how to add the key. The key itself never comes here. */
export function ModelSettings() {
  const t = useT()
  const online = useServer((s) => s.online)
  const models = useServer((s) => s.models)
  const [status, setStatus] = useState<ServerStatus | null>(null)
  const section = useRef<HTMLDivElement>(null)
  const { hash } = useLocation()
  useEffect(() => {
    if (hash === '#models') section.current?.scrollIntoView({ block: 'center' })
  }, [hash])
  useEffect(() => {
    if (online === false) return
    void connect(true)
    api.status().then(setStatus, (error: unknown) => noteFailure(codeOf(error)))
  }, [online])

  const deepseek = models?.providers.find((p) => p.id === 'deepseek')
  const wantsKey = deepseek?.error === 'no_key' || deepseek?.error === 'bad_key'
  return (
    <div ref={section} id="models">
      <Panel title={t.models.title}>
        {online === false && <p>{t.errors.offline}</p>}
        {online !== false && !models && (
          <p className={page.muted} role="status">
            {t.models.checking}
          </p>
        )}
        {online !== false && models && (
          <>
            <div className={page.row}>
              <h3>{t.models.choose}</h3>
              <ModelPicker framed />
            </div>
            {models.providers.map((provider) => (
              <Provider key={provider.id} provider={provider} />
            ))}
            {wantsKey && (
              <div className={css.key}>
                <h3>{t.models.addKey}</h3>
                <ol>
                  <li>{t.models.addKeySteps.create}</li>
                  <li>
                    {t.models.addKeySteps.save} <code>{ADD_KEY}</code>
                  </li>
                  <li>{t.models.addKeySteps.check}</li>
                </ol>
                <p>
                  {t.models.keyStays} {status && <code>{status.env_path}</code>}
                </p>
                <a href={KEYS} target="_blank" rel="noopener noreferrer">
                  {t.models.getKey}
                </a>
              </div>
            )}
          </>
        )}
        {status?.env_exposed && (
          <div role="alert" className={css.exposed}>
            <p>
              <Icon name="warning" size={18} />
              {t.models.exposed}
            </p>
            <code>chmod 600 {status.env_path}</code>
          </div>
        )}
      </Panel>
    </div>
  )
}
