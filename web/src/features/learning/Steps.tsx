import { useState } from 'react'
import { api, type ModelInfo, type Source, type Work } from '../../api/client'
import { Button } from '../../design/controls'
import { Station, Stations } from '../../design/Stations'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { sources, watchWork } from '../../state/learning'
import { nextModel, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { hasLoss, stageText } from './facts'
import { NewTestDialog } from './NewTestDialog'

/** The model that may work with something: the chosen one, or for private things one on this computer. Null if there is none. */
export function useWorker(localOnly: boolean): ModelInfo | null {
  const models = useServer((s) => s.models)
  const chosen = nextModel(models, useSettings((s) => s.model))
  if (!localOnly || chosen?.local) return chosen
  return models?.providers.flatMap((provider) => provider.models).find((model) => model.local && !model.exceeds_memory) ?? null
}

/** Roughly how many tokens a letter takes, with the instructions that go with the text. As the server counts them. */
const TOKENS = { ru: 0.6, other: 0.4 }

/** How far Argus has come with a source: whether it read it, studied it, and proved that it knows it. */
export function Steps({ source, work }: { source: Source; work: Work | null }) {
  const t = useT()
  const f = useFormats()
  const language = useSettings((s) => s.language)
  const worker = useWorker(source.local_only)
  const known = useServer((s) => s.models !== null)
  const { busy, failed, act } = useAct()
  const [testing, setTesting] = useState(false)
  const { id, passages, studied, check, read_at } = source
  const rest = passages - studied
  const all = rest <= 0

  const study = () =>
    act(async () => {
      await sources.alter(api.studySource(id, { model: worker?.id ?? null, language, all }))
      void watchWork()
    })
  const stop = () =>
    act(async () => {
      await sources.alter(api.stopSource(id))
      void watchWork()
    })
  const tokens = source.kept_chars * (source.language === 'ru' ? TOKENS.ru : TOKENS.other) * (all ? 1 : rest / passages)
  const now = work && stageText(t, work)
  const reading = work?.task === 'read' ? now : null
  const studying = work?.task === 'study' ? now : null
  const stopButton = (
    <Button icon="stop" active disabled={busy} onClick={() => void stop()}>
      {t.shell.stop}
    </Button>
  )
  return (
    <>
      <Stations>
        <Station
          name={t.learning.steps.read}
          done={read_at !== null}
          state={reading ?? [hasLoss(source) ? t.learning.readPartly : t.learning.readAll, read_at && f.moment(read_at)].filter(Boolean).join(', ')}
        >
          {reading && stopButton}
        </Station>
        <Station
          name={t.learning.steps.studied}
          done={studied > 0 && all}
          state={
            studying ??
            (studied === 0 ? t.learning.notYetStudied : all ? t.learning.readAll : t.learning.share(Math.floor((studied / passages) * 100)))
          }
        >
          {studying && stopButton}
          {!work && passages > 0 && (
            <>
              <Button disabled={busy || !worker} onClick={() => void study()}>
                {studied === 0 ? t.learning.studyNow : all ? t.learning.studyAgain : t.learning.studyRest}
              </Button>
              <small>
                {worker?.local
                  ? t.learning.localWorker
                  : worker
                    ? t.learning.studyCost(worker.label, f.compact(Math.max(100, Math.round(tokens / 100) * 100)))
                    : known && source.local_only && t.learning.noWorker}
              </small>
            </>
          )}
        </Station>
        <Station
          name={t.learning.steps.tested}
          done={check !== null}
          state={check ? [t.learning.score(check.right, check.asked), f.moment(check.at)].join(', ') : t.learning.notYetStudied}
        >
          {passages > 0 && <Button onClick={() => setTesting(true)}>{t.learning.test}</Button>}
        </Station>
      </Stations>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <NewTestDialog open={testing} onClose={() => setTesting(false)} about={{ source: id }} />
    </>
  )
}
