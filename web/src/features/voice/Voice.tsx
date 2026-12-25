import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, type VoiceInfo } from '../../api/client'
import { BIN_COUNT, levels } from '../../audio/levels'
import { Button, Chosen, IconButton, Select, Slider, Switch } from '../../design/controls'
import { detailText, DICTIONARIES, errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { useAssistant } from '../../state/assistant'
import { useAct } from '../../state/useAct'
import { LANGUAGES, useSettings, VOICE_SPEEDS, type Language } from '../../state/settings'
import { useSaying, useVoice, voices } from '../../state/voice'
import { stopSpeaking } from '../../voice/speaker'
import { endVoice, sayText, startVoice, toggleTalking } from '../../voice/talking'
import { Fetching } from '../learning/Fetching'
import { Page, Panel } from '../Page'
import css from '../page.module.css'
import own from './Voice.module.css'

const CLIP_PEAK = 0.985
const CLIP_HOLD_MS = 2500

/** Draws the live spectrum straight to the page, and reports clipping. */
function Meter({ on, onClip }: { on: boolean; onClip: (clipping: boolean) => void }) {
  const t = useT()
  const bars = useRef<HTMLDivElement>(null)
  const meter = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!on) return
    const nodes = [...(bars.current?.children ?? [])] as HTMLElement[]
    const host = meter.current
    let id = 0
    let clippedAt = -Infinity
    let clipping = false
    const draw = (now: number) => {
      id = requestAnimationFrame(draw)
      const { bins, level, peak } = levels.read()
      nodes.forEach((n, i) => (n.style.transform = `scaleY(${Math.max(0.03, bins[i] ?? 0)})`))
      host?.setAttribute('aria-valuenow', String(Math.round(level * 100)))
      if (peak >= CLIP_PEAK) clippedAt = now
      const next = now - clippedAt < CLIP_HOLD_MS
      if (next !== clipping) onClip((clipping = next))
    }
    id = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(id)
      nodes.forEach((n) => (n.style.transform = ''))
      host?.setAttribute('aria-valuenow', '0')
      onClip(false)
    }
  }, [on, onClip])
  return (
    <div
      ref={meter}
      role="meter"
      aria-label={t.voice.level}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={0}
      className={own.meter}
      data-on={on}
    >
      <div ref={bars} className={own.bars}>
        {Array.from({ length: BIN_COUNT }, (_, i) => (
          <i key={i} />
        ))}
      </div>
    </div>
  )
}

const nameOf = (language: Language) => DICTIONARIES[language].languageName

/** How the user talks with Argus. */
function Conversation() {
  const t = useT()
  const navigate = useNavigate()
  const { language, spoken, pause, interrupting, byName, update } = useSettings()
  return (
    <Panel title={t.voice.conversation}>
      <p className={own.hint}>{t.voice.conversationHint}</p>
      <div className={own.controls}>
        <Button icon="voice" onClick={() => toggleTalking(() => void navigate('/'))}>
          {t.voice.start}
        </Button>
      </div>
      <label className={own.device}>
        <span>{t.voice.spoken}</span>
        <Select
          value={spoken ?? ''}
          onChange={(e) => update({ spoken: (e.target.value || null) as Language | 'any' | null })}
        >
          <option value="">{t.voice.spokenSame(nameOf(language))}</option>
          {LANGUAGES.map((one) => (
            <option key={one} value={one}>
              {nameOf(one)}
            </option>
          ))}
          <option value="any">{t.voice.spokenAny}</option>
        </Select>
      </label>
      <div className={own.device}>
        <span>{t.voice.pause}</span>
        <Chosen label={t.voice.pause} value={pause} names={t.voice.pauses} onChange={(value) => update({ pause: value })} />
      </div>
      <div className={css.row}>
        <div>
          <h3 id="interrupting">{t.voice.interrupting}</h3>
          <p className={css.muted}>{t.voice.interruptingHint}</p>
        </div>
        <Switch labelledBy="interrupting" checked={interrupting} onChange={(value) => update({ interrupting: value })} />
      </div>
      <div className={css.row}>
        <div>
          <h3 id="by-name">{t.voice.byName}</h3>
          <p className={css.muted}>{t.voice.byNameHint}</p>
        </div>
        <Switch labelledBy="by-name" checked={byName} onChange={(value) => update({ byName: value })} />
      </div>
    </Panel>
  )
}

/** The devices with a name. Without permission, browsers list them without one. */
function useMicrophones(asked: boolean): MediaDeviceInfo[] {
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([])
  useEffect(() => {
    const media = navigator.mediaDevices as MediaDevices | undefined
    if (!media) return
    let current = true
    const load = async () => {
      const all = await media.enumerateDevices().catch(() => [])
      if (current) setDevices(all.filter((d) => d.kind === 'audioinput' && d.label && d.deviceId !== 'default'))
    }
    void load()
    media.addEventListener('devicechange', load)
    return () => {
      current = false
      media.removeEventListener('devicechange', load)
    }
  }, [asked])
  return devices
}

/** Whether the microphone works, and how well Argus understands. */
function Microphone() {
  const t = useT()
  const f = useFormats()
  const detail = useAssistant((s) => s.detail)
  const { mode, phase, heard, took, ignored } = useVoice()
  const { micDeviceId, update } = useSettings()
  const [clipping, setClipping] = useState(false)
  const trying = mode === 'try'
  const on = trying && phase !== 'opening'
  const devices = useMicrophones(on)
  const { value } = voices.useLoaded()
  useEffect(() => endVoice, [])

  const chooseDevice = (id: string) => {
    update({ micDeviceId: id || null })
    if (trying) void startVoice('try')
  }
  return (
    <Panel title={t.voice.input}>
      <Meter on={trying} onClip={setClipping} />
      {clipping && (
        <p role="alert" className={own.warning}>
          {t.voice.clipping}
        </p>
      )}
      <div className={own.understood} role="status">
        {trying && heard ? <q>{heard}</q> : <p className={css.muted}>{t.voice.tryHint}</p>}
        {trying && (
          <p className={css.muted}>
            {phase !== 'waiting' ? t.voice.phases[phase] : ignored === 'nothing' ? t.voice.nothing : took !== null ? t.voice.took(f.number(Math.round(took / 100) / 10)) : t.voice.phases.waiting}
          </p>
        )}
        {!trying && detail && (detail.startsWith('mic_') || detail.startsWith('no_')) && <p>{detailText(t, detail)}</p>}
      </div>
      <div className={own.controls}>
        <Button icon={trying ? 'stop' : 'mic'} active={trying} onClick={() => (trying ? endVoice() : void startVoice('try'))}>
          {trying ? t.voice.endTry : t.voice.try}
        </Button>
      </div>
      <label className={own.device}>
        <span>{t.voice.device}</span>
        <Select value={micDeviceId ?? ''} onChange={(e) => chooseDevice(e.target.value)}>
          <option value="">{t.voice.deviceDefault}</option>
          {devices.map((d) => (
            <option key={d.deviceId} value={d.deviceId}>
              {d.label}
            </option>
          ))}
        </Select>
      </label>
      <p className={css.muted}>
        {devices.length === 0 && `${t.voice.deviceHidden} `}
        {t.voice.privacy}
      </p>
      {value && (
        <>
          <h3 className={own.models}>{t.voice.models}</h3>
          <dl className={css.facts}>
            {LANGUAGES.map((language) => (
              <div key={language}>
                <dt>{nameOf(language)}</dt>
                <dd>{value.hears[language] ?? t.voice.noModel}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </Panel>
  )
}

/** While something is on its way, it is looked again how far it is. (ms) */
const LOOK_AGAIN = 1000

/** The voices that were learned from people. They are fetched only when the user presses the button. */
function NaturalVoices({ all }: { all: VoiceInfo[] }) {
  const t = useT()
  const f = useFormats()
  const { act, busy, failed } = useAct()
  const natural = all.filter((voice) => voice.natural)
  const arriving = natural.some((voice) => voice.installation && !voice.installation.error)
  useEffect(() => {
    if (!arriving) return
    const timer = window.setInterval(() => void voices.load(), LOOK_AGAIN)
    return () => window.clearInterval(timer)
  }, [arriving])
  if (natural.length === 0) return null
  return (
    <section className={own.natural} aria-labelledby="natural">
      <h3 id="natural">{t.voice.natural}</h3>
      <p className={css.muted}>{t.voice.naturalHint}</p>
      <ul>
        {natural.map(({ id, language, name, sounds, installed, installation, size, source, license }) => {
          const last = id.replace('natural/', '')
          const about = `${nameOf(language)}, ${(name ?? t.voice.kinds[sounds]).toLocaleLowerCase()}`
          const error = installation?.error
          return (
            <li key={id} data-here={installed || undefined}>
              <div>
                {nameOf(language)}
                <small>
                  {[name ?? t.voice.kinds[sounds], f.size(size ?? 0), source, license?.includes('NC') ? t.voice.notForBusiness : null]
                    .filter(Boolean)
                    .join(' · ')}
                </small>
                {error && (
                  <small role="alert" className={own.failed}>
                    {errorText(t, error)}
                  </small>
                )}
              </div>
              {installation && !error ? (
                <Fetching
                  label={t.voice.fetching(about)}
                  progress={installation.progress}
                  stop={t.voice.stopFetching(about)}
                  onStop={() => void act(() => voices.alter(api.removeVoice(last)))}
                />
              ) : installed ? (
                <IconButton
                  icon="trash"
                  label={t.voice.removeVoice(about)}
                  disabled={busy}
                  onClick={() => void act(() => voices.alter(api.removeVoice(last)))}
                />
              ) : (
                <Button
                  icon="download"
                  aria-label={`${t.voice.fetch}: ${about}`}
                  disabled={busy}
                  onClick={() => void act(() => voices.alter(api.installVoice(last)))}
                >
                  {t.voice.fetch}
                </Button>
              )}
            </li>
          )
        })}
      </ul>
      {failed && (
        <p role="alert" className={own.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </section>
  )
}

/** How Argus sounds. */
function Sound() {
  const t = useT()
  const f = useFormats()
  const { value } = voices.useLoaded()
  const { voices: chosen, voiceSpeed, voiceVolume, aloud, update } = useSettings()
  const about = useSaying((s) => s.about)
  useEffect(() => stopSpeaking, [])
  const label = (voice: VoiceInfo) =>
    [voice.name ?? t.voice.kinds[voice.sounds], voice.natural ? null : t.voice.simple].filter(Boolean).join(', ')
  const there = value?.voices.filter((voice) => voice.installed) ?? []
  return (
    <Panel title={t.voice.output}>
      {LANGUAGES.map((language) => {
        const mine = there.filter((voice) => voice.language === language)
        const example = `example-${language}`
        return (
          <div key={language} className={own.voice}>
            <span>{nameOf(language)}</span>
            <Select
              aria-label={`${t.voice.voice}: ${nameOf(language)}`}
              value={chosen[language] ?? ''}
              disabled={mine.length === 0}
              onChange={(e) => update({ voices: { ...chosen, [language]: e.target.value || null } })}
            >
              <option value="">{t.voice.bestVoice}</option>
              {mine.map((voice) => (
                <option key={voice.id} value={voice.id}>
                  {label(voice)}
                </option>
              ))}
            </Select>
            <Button
              icon={about === example ? 'stop' : 'play'}
              aria-label={`${about === example ? t.voice.endReading : t.voice.listen}: ${nameOf(language)}`}
              disabled={mine.length === 0}
              onClick={() => (about === example ? stopSpeaking() : sayText(example, DICTIONARIES[language].voice.example, language))}
            >
              {about === example ? t.voice.endTry : t.voice.listen}
            </Button>
          </div>
        )
      })}
      {there.length > 0 && !there.some((voice) => voice.natural) && <p className={css.muted}>{t.voice.simpleHint}</p>}
      <NaturalVoices all={value?.voices ?? []} />
      <Slider
        label={t.voice.speed}
        value={voiceSpeed}
        range={VOICE_SPEEDS}
        step={0.1}
        shown={`${f.number(Math.round(voiceSpeed * 10) / 10)}×`}
        onChange={(speed) => update({ voiceSpeed: speed })}
      />
      <Slider
        label={t.voice.volume}
        value={voiceVolume}
        range={[0, 1]}
        step={0.05}
        shown={`${Math.round(voiceVolume * 100)} %`}
        onChange={(volume) => update({ voiceVolume: volume })}
      />
      <div className={css.row}>
        <div>
          <h3 id="aloud">{t.voice.aloud}</h3>
          <p className={css.muted}>{t.voice.aloudHint}</p>
        </div>
        <Switch labelledBy="aloud" checked={aloud} onChange={(on) => update({ aloud: on })} />
      </div>
    </Panel>
  )
}

/** What only the user can install. */
function Lacking() {
  const t = useT()
  const value = voices.use((s) => s.value)
  if (!value) return null
  const [text, program] = !value.apart ? [t.voice.noSandbox, 'bubblewrap'] : value.voices.length === 0 ? [t.voice.noVoice, 'espeak-ng'] : []
  if (!program) return null
  return (
    <Panel>
      <p className={own.hint}>{text}</p>
      <pre className={own.command} tabIndex={0}>
        sudo apt install {program}
      </pre>
    </Panel>
  )
}

export function Voice() {
  const t = useT()
  return (
    <Page title={t.nav.voice} lead={t.voice.lead}>
      <Lacking />
      <div className={css.columns}>
        <div className={css.stack}>
          <Conversation />
          <Sound />
        </div>
        <Microphone />
      </div>
    </Page>
  )
}
