import { useId } from 'react'
import { useNavigate } from 'react-router'
import type { ModelInfo, Thinking } from '../../api/client'
import { Button, Choice, Popover, Segmented } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT, type Dictionary } from '../../i18n'
import { useFormats, type Formats } from '../../i18n/formats'
import { connect, findModel, nextModel, useServer, ownName } from '../../state/server'
import { useSettings } from '../../state/settings'
import css from './ModelPicker.module.css'

const about = (model: ModelInfo, t: Dictionary, f: Formats) =>
  [
    t.models.context(f.compact(model.context)),
    model.vision && t.models.vision,
    model.exceeds_memory && t.models.tooLarge,
  ]
    .filter(Boolean)
    .join(', ')

function ModelChoice({ model, chosen, onChoose }: { model: ModelInfo; chosen: boolean; onChoose: () => void }) {
  const t = useT()
  const f = useFormats()
  return (
    <Choice role="menuitemradio" aria-checked={chosen} className={css.choice} onClick={onChoose}>
      <span>
        {model.label}
        <small>{about(model, t, f)}</small>
      </span>
      {chosen && <Icon name="check" size={18} />}
    </Choice>
  )
}

/** Every model, sorted by where the conversation goes, because that is what matters most. */
function Models({ close }: { close: () => void }) {
  const t = useT()
  const navigate = useNavigate()
  const models = useServer((s) => s.models)
  const { model: chosen, thinking, update } = useSettings()
  const headings = useId()
  const next = nextModel(models, chosen)
  const usual = findModel(models, models?.usual)
  const unknown = models ? t.models.none : t.models.checking
  const providers = models?.providers ?? []
  const local = providers.flatMap((p) => p.models).filter((m) => m.local)
  const remote = providers
    .map((p) => ({ ...p, models: p.models.filter((m) => !m.local) }))
    .filter((p) => p.models.length > 0)
  const choose = (model: string | null) => {
    update({ model })
    close()
  }
  const levels: Thinking[] = next && next.thinking.length > 1 ? next.thinking : []
  return (
    <>
      <div role="menu" aria-label={t.models.title}>
        <Choice role="menuitemradio" aria-checked={chosen === null} className={css.choice} onClick={() => choose(null)}>
          <span>
            {t.models.auto}
            <small>{usual ? t.models.autoNow(usual.label) : unknown}</small>
          </span>
          {chosen === null && <Icon name="check" size={18} />}
        </Choice>
        {local.length > 0 && (
          <div role="group" aria-labelledby={`${headings}-local`} className={css.group}>
            <h3 id={`${headings}-local`}>
              <Icon name="computer" size={16} />
              {t.models.local}
            </h3>
            <p>{t.models.localHint}</p>
            {local.map((m) => (
              <ModelChoice key={m.id} model={m} chosen={m.id === chosen} onChoose={() => choose(m.id)} />
            ))}
          </div>
        )}
        {remote.map((p) => (
          <div key={p.id} role="group" aria-labelledby={`${headings}-${p.id}`} className={css.group}>
            <h3 id={`${headings}-${p.id}`}>
              <Icon name="cloud" size={16} />
              {t.models.cloud}
            </h3>
            <p>{t.models.cloudHint(p.label)}</p>
            {p.models.map((m) => (
              <ModelChoice key={m.id} model={m} chosen={m.id === chosen} onChoose={() => choose(m.id)} />
            ))}
          </div>
        ))}
      </div>
      {levels.length > 0 && (
        <div className={css.group}>
          <h3>{t.models.thinking}</h3>
          <Segmented<Thinking | 'auto'>
            label={t.models.thinking}
            value={thinking && levels.includes(thinking) ? thinking : 'auto'}
            options={(['auto', ...levels] as const).map((value) => ({ value, label: t.models.levels[value] }))}
            onChange={(value) => update({ thinking: value === 'auto' ? null : value })}
          />
        </div>
      )}
      <div className={css.group}>
        {providers
          .filter((p) => p.error)
          .map((p) => (
            <p key={p.id}>
              {p.label}: {errorText(t, p.error!)}
            </p>
          ))}
        <Button
          icon="settings"
          quiet
          onClick={() => {
            close()
            void navigate('/settings#models')
          }}
        >
          {t.models.manage}
        </Button>
      </div>
    </>
  )
}

/** Which model answers next, and whether the conversation leaves this computer for it. */
export function ModelPicker({ framed }: { framed?: boolean }) {
  const t = useT()
  const models = useServer((s) => s.models)
  const { model: chosen, thinking } = useSettings()
  const next = nextModel(models, chosen)
  const gone = models && chosen && !next
  // Until the list has arrived, nothing is known. To say that there is no model would be wrong.
  const unknown = models ? t.models.none : t.models.checking
  const name = next?.label ?? (chosen ? ownName(chosen.slice(0, chosen.indexOf('/')), chosen.slice(chosen.indexOf('/') + 1)) : unknown)
  const level = next && thinking && next.thinking.length > 1 && next.thinking.includes(thinking) ? t.models.levelNow[thinking] : ''
  return (
    <Popover
      label={t.models.choose}
      className={css.panel}
      button={(opens) => (
        <button
          type="button"
          className={css.button}
          data-framed={framed || undefined}
          data-gone={gone || undefined}
          aria-label={`${t.models.choose}: ${name}${level && `, ${level}`}${gone ? `, ${t.models.gone}` : ''}`}
          title={next ? (next.local ? t.models.local : t.models.cloud) : undefined}
          onClick={() => void connect(true)}
          {...opens}
        >
          {(next || gone) && <Icon name={!next ? 'warning' : next.local ? 'computer' : 'cloud'} size={17} />}
          <span>{name}</span>
          {level && <small>{level}</small>}
          <Icon name="chevron" size={13} />
        </button>
      )}
    >
      {(close) => <Models close={close} />}
    </Popover>
  )
}
