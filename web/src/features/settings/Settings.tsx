import { useState } from 'react'
import { useNavigate } from 'react-router'
import { Button, Segmented, Switch } from '../../design/controls'
import { DICTIONARIES, useT } from '../../i18n'
import { ASSISTANT_STATES, useAssistant } from '../../state/assistant'
import { LANGUAGES, MOTION_CHOICES, QUALITY_CHOICES, TEXT_SIZES, useSettings } from '../../state/settings'
import { useTelemetry } from '../../state/telemetry'
import { Page, Panel } from '../Page'
import css from '../page.module.css'
import { DataSettings } from './Data'
import { ModelSettings } from './Models'

export function Settings() {
  const t = useT()
  const s = useSettings()
  const tier = useTelemetry((x) => x.tier)
  const navigate = useNavigate()
  const [wasReset, setWasReset] = useState(false)
  const preview = (state: (typeof ASSISTANT_STATES)[number]) => {
    useAssistant.getState().setPreview(state)
    void navigate('/')
  }
  return (
    <Page title={t.nav.settings} lead={t.settings.lead}>
      <ModelSettings />

      <Panel title={t.settings.language}>
        <Segmented
          label={t.settings.language}
          value={s.language}
          options={LANGUAGES.map((l) => ({ value: l, label: DICTIONARIES[l].languageName }))}
          onChange={(language) => s.update({ language })}
        />
      </Panel>

      <Panel title={t.settings.appearance}>
        <div className={css.row}>
          <h3>{t.settings.textSize}</h3>
          <Segmented
            label={t.settings.textSize}
            value={s.textSize}
            options={TEXT_SIZES.map((n) => ({ value: n, label: `${n}%` }))}
            onChange={(textSize) => s.update({ textSize })}
          />
        </div>
        <div className={css.row}>
          <div>
            <h3 id="contrast">{t.settings.contrast}</h3>
            <p className={css.muted}>{t.settings.contrastHint}</p>
          </div>
          <Switch
            labelledBy="contrast"
            checked={s.highContrast}
            onChange={(highContrast) => s.update({ highContrast })}
          />
        </div>
        <div className={css.row}>
          <div>
            <h3>{t.settings.motion}</h3>
            <p className={css.muted}>{t.settings.motionHint}</p>
          </div>
          <Segmented
            label={t.settings.motion}
            value={s.motion}
            options={MOTION_CHOICES.map((m) => ({ value: m, label: t.settings.motions[m] }))}
            onChange={(motion) => s.update({ motion })}
          />
        </div>
      </Panel>

      <Panel title={t.settings.graphics}>
        <div className={css.row}>
          <div>
            <h3>{t.settings.quality}</h3>
            <p className={css.muted}>
              {t.settings.qualityHint}
              {s.quality === 'auto' && tier && ` ${t.settings.inUse(t.settings.qualities[tier])}.`}
            </p>
          </div>
          <Segmented
            label={t.settings.quality}
            value={s.quality}
            options={QUALITY_CHOICES.map((q) => ({ value: q, label: t.settings.qualities[q] }))}
            onChange={(quality) => s.update({ quality })}
          />
        </div>
      </Panel>

      <DataSettings />

      <Panel title={t.settings.core}>
        <p className={css.muted} style={{ marginBottom: 14 }}>
          {t.settings.coreHint}
        </p>
        <div className={css.actions}>
          {ASSISTANT_STATES.map((state) => (
            <Button key={state} onClick={() => preview(state)}>
              {t.states[state]}
            </Button>
          ))}
        </div>
      </Panel>

      <div className={css.actions} style={{ alignItems: 'center' }}>
        <Button
          onClick={() => {
            s.reset()
            setWasReset(true)
          }}
        >
          {t.settings.reset}
        </Button>
        <span role="status" className={css.muted}>
          {wasReset && t.settings.resetDone}
        </span>
      </div>
    </Page>
  )
}
