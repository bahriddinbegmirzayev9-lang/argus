import { useId, useRef, useState } from 'react'
import { api, type ImportPreview, type MemoryOverview, type MemoryPolicy } from '../../api/client'
import { say } from '../../app/ui'
import { Confirm } from '../../design/Confirm'
import { Button, SaveLink, Segmented, Switch } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { memories } from '../../state/memories'
import { nextModel, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import { useAct } from '../../state/useAct'
import { during } from '../../state/work'
import page from '../page.module.css'
import { Panel } from '../Page'
import { ImportDialog } from './ImportDialog'
import css from './Memory.module.css'
import { Lifetime } from './MemoryEditor'

export function Policy({ policy }: { policy: MemoryPolicy }) {
  const t = useT()
  const id = useId()
  const { failed, act } = useAct()
  const change = (wanted: Partial<MemoryPolicy>) =>
    void act(() => memories.alter(api.setMemoryPolicy({ ...policy, ...wanted })))
  return (
    <Panel title={t.memory.policy}>
      <div className={css.policy}>
        <div>
          <h3>{t.memory.learn}</h3>
          <Segmented
            label={t.memory.learn}
            value={policy.learn}
            options={(['ask', 'self', 'off'] as const).map((value) => ({ value, label: t.memory.learns[value] }))}
            onChange={(learn) => change({ learn })}
          />
          <p>{t.memory.learnHints[policy.learn]}</p>
        </div>
        {policy.learn !== 'off' && (
          <div>
            <h3>{t.memory.lifetime}</h3>
            <Lifetime
              label={t.memory.lifetime}
              days={policy.lifetime_days}
              onChange={(lifetime_days) => change({ lifetime_days })}
            />
          </div>
        )}
        <div>
          <div className={css.switched}>
            <h3 id={id}>{t.memory.use}</h3>
            <Switch labelledBy={id} checked={policy.use} onChange={(use) => change({ use })} />
          </div>
          <p>{t.memory.useHint}</p>
        </div>
      </div>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </Panel>
  )
}

/** Looking for contradictions, saving, adding and forgetting. */
export function Care({ overview }: { overview: MemoryOverview }) {
  const t = useT()
  const models = useServer((s) => s.models)
  const chosen = useSettings((s) => s.model)
  const model = nextModel(models, chosen)
  const comparison = useAct()
  const reading = useAct()
  const failed = comparison.failed ?? reading.failed
  const [found, setFound] = useState<string | null>(null)
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [asking, setAsking] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const count = overview.memories.length

  const compare = () =>
    comparison.act(async () => {
      setFound(null)
      const { conflicts, compared } = await memories.alter(during('learning', api.compareMemories(model?.id ?? null)))
      setFound(conflicts.length > 0 ? null : t.memory.compared(compared))
    })
  return (
    <Panel>
      <div className={css.policy}>
        {model && count > 1 && (
          <div>
            <Button icon="search" disabled={comparison.busy} onClick={() => void compare()}>
              {comparison.busy ? t.memory.comparing : t.memory.compare}
            </Button>
            <p>
              {t.memory.compareHint(model.label)} {!model.local && t.memory.compareRemote}
            </p>
            <p role="status">{found}</p>
          </div>
        )}
        <div>
          <h3>{t.memory.data}</h3>
          <div className={page.actions}>
            {count > 0 && <SaveLink href={api.memoriesUrl}>{t.memory.export}</SaveLink>}
            <Button icon="upload" onClick={() => file.current?.click()}>
              {t.memory.import}
            </Button>
            <input
              ref={file}
              type="file"
              accept=".json,application/json"
              aria-label={t.memory.import}
              hidden
              onChange={(e) => {
                const chosenFile = e.target.files?.[0]
                e.target.value = ''
                if (chosenFile) void reading.act(async () => setPreview(await api.previewImport(await chosenFile.text())))
              }}
            />
            {count > 0 && (
              <Button quiet icon="trash" className={css.danger} onClick={() => setAsking(true)}>
                {t.memory.forgetAll}
              </Button>
            )}
          </div>
        </div>
      </div>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <ImportDialog preview={preview} onClose={() => setPreview(null)} />
      <Confirm
        open={asking}
        title={t.memory.forgetAllTitle}
        action={t.memory.forgetAll}
        onClose={() => setAsking(false)}
        onConfirm={async () => say(t.memory.forgotten(await memories.alter(api.removeMemories())))}
      >
        <p>{t.memory.forgetAllText(count)}</p>
        <p>{t.memory.inBackups}</p>
      </Confirm>
    </Panel>
  )
}
