import { useId, type ReactNode } from 'react'
import { api, type Abilities as Able, type SpeechPolicy } from '../../api/client'
import { Button, Select } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { abilities, useAbilities } from '../../state/abilities'
import { findModel, useServer } from '../../state/server'
import { useAct } from '../../state/useAct'
import { Panel } from '../Page'
import css from './Abilities.module.css'
import { Fetching } from './Fetching'

const LANGUAGES = ['uz', 'ru', 'en'] as const

/** Something that Argus can do here, or cannot. */
function Ability({ name, ready = true, children }: { name: string; ready?: boolean; children?: ReactNode }) {
  return (
    <li data-ready={ready || undefined}>
      <div>
        {name}
        {children}
      </div>
    </li>
  )
}

/** Which model writes down what is said, for each language. */
function Speech({ able: { speech, speech_policy, speech_now }, act }: { able: Able; act: Act }) {
  const t = useT()
  const id = useId()
  const choose = (change: Partial<SpeechPolicy>) => act(() => abilities.alter(api.chooseSpeech({ ...speech_policy, ...change })))
  return (
    <>
      <small>{t.learning.abilities.heardBy}</small>
      <dl className={css.speech}>
        {LANGUAGES.map((language) => {
          const able = speech.filter((model) => model.languages.includes(language))
          return (
            <div key={language}>
              <dt id={`${id}-${language}`}>{t.creator.languages[language]}</dt>
              <dd>
                {able.length > 1 ? (
                  <Select
                    aria-labelledby={`${id}-${language}`}
                    value={speech_now[language] ?? ''}
                    onChange={(e) => void choose({ [language]: e.target.value })}
                  >
                    {able.map((model) => (
                      <option key={model.id} value={model.id}>
                        {model.label}
                      </option>
                    ))}
                  </Select>
                ) : (
                  (able[0]?.label ?? t.learning.abilities.noModel)
                )}
              </dd>
            </div>
          )
        })}
      </dl>
    </>
  )
}

/** Finding passages by what they mean. The model for it is only fetched when the user says so. */
function Meaning({ able: { meaning, meant, passages, installation }, act, busy }: { able: Able; act: Act; busy: boolean }) {
  const t = useT()
  const f = useFormats()
  const words = t.learning.abilities
  if (!meaning) return <small>{words.noOllama}</small>
  if (meaning.installed)
    return (
      <small>
        {meant < passages ? words.prepared(meaning.id, f.number(meant), f.number(passages)) : words.allPrepared(meaning.id)}
      </small>
    )
  const fetching = installation && !installation.error
  return (
    <>
      <small>{words.meaningHint}</small>
      {installation?.error && (
        <small role="alert" className={css.failed}>
          {errorText(t, installation.error)}
        </small>
      )}
      {fetching ? (
        <Fetching
          label={words.fetching}
          progress={installation.progress}
          stop={words.stop}
          onStop={() => void act(() => abilities.alter(api.stopInstalling()))}
        />
      ) : (
        <Button
          icon="download"
          disabled={busy}
          onClick={() => void act(() => abilities.alter(api.installMeaning()))}
        >
          {words.fetch(f.size(meaning.size))}
        </Button>
      )}
      {!fetching && <small>{words.from(meaning.id, meaning.origin)}</small>}
    </>
  )
}

type Act = (work: () => Promise<unknown>) => Promise<unknown>

/** What Argus can read on this computer, and what is missing for the rest. */
export function Abilities() {
  const t = useT()
  const { value: able } = useAbilities()
  const { act, busy, failed } = useAct()
  const models = useServer((s) => s.models)
  const [seer] = able?.sight ?? []
  const hears = able !== null && Object.values(able.speech_now).some(Boolean)
  const words = t.learning.abilities
  return (
    <Panel title={t.learning.canRead}>
      <ul className={css.abilities} aria-busy={!able}>
        <Ability name={words.documents} />
        <Ability name={words.web} />
        <Ability name={words.code} />
        <Ability name={words.own} />
        {able && (
          <>
            <Ability name={words.pictures} ready={seer !== undefined}>
              <small>{seer === undefined ? words.nobodySees : words.seenBy(findModel(models, seer)?.label ?? seer)}</small>
              {!able.scans && <small>{words.noScans}</small>}
            </Ability>
            <Ability name={words.recordings} ready={able.media && hears}>
              {!able.media ? (
                <small>{words.noFfmpeg}</small>
              ) : hears ? (
                <Speech able={able} act={act} />
              ) : (
                <small>{words.nobodyHears}</small>
              )}
            </Ability>
            <Ability name={words.youtube} ready={able.videos}>
              {!able.videos && <small>{words.noYoutube}</small>}
            </Ability>
            <Ability name={words.meaning} ready={able.meaning?.installed === true}>
              <Meaning able={able} act={act} busy={busy} />
            </Ability>
          </>
        )}
      </ul>
      {able && !able.apart && <p className={css.failed}>{words.unprotected}</p>}
      {failed && (
        <p role="alert" className={css.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </Panel>
  )
}
