import { useCallback, useEffect, useState } from 'react'
import { say } from '../../app/ui'
import { api, type HandModel } from '../../api/client'
import { Button, Select, Slider, Switch } from '../../design/controls'
import { restartHands, startHands, stopHands } from '../../hands/tracker'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { GESTURES, HAND_ACTIONS, handModel, RANGES, useHands, useHandSettings, type HandAction } from '../../state/hands'
import { useAct } from '../../state/useAct'
import { Page, Panel } from '../Page'
import css from '../page.module.css'
import { Calibration } from './Calibration'
import { Face } from './Face'
import own from './Gesture.module.css'
import { Practice } from './Practice'
import { Preview } from './Preview'

/** The names of cameras. Without permission, browsers list them without one. */
function useCameras(on: boolean): MediaDeviceInfo[] {
  const [cameras, setCameras] = useState<MediaDeviceInfo[]>([])
  useEffect(() => {
    const media = navigator.mediaDevices as MediaDevices | undefined
    if (!media) return
    let current = true
    const load = async () => {
      const all = await media.enumerateDevices().catch(() => [])
      if (current) setCameras(all.filter((device) => device.kind === 'videoinput' && device.label))
    }
    void load()
    media.addEventListener('devicechange', load)
    return () => {
      current = false
      media.removeEventListener('devicechange', load)
    }
  }, [on])
  return cameras
}

/** The file is fetched when the user says so, and never by itself. */
function Missing({ model }: { model: HandModel }) {
  const t = useT()
  const f = useFormats()
  const { busy, failed, act } = useAct()
  return (
    <div className={own.missing}>
      <h3>{t.hands.model.title}</h3>
      <p>{t.hands.model.text}</p>
      <p className="reading">
        {model.name}, {f.size(model.size)}, {model.source}
      </p>
      <Button icon="download" disabled={busy} onClick={() => void act(() => handModel.alter(api.installHandModel()))}>
        {busy ? t.hands.model.getting : t.hands.model.get}
      </Button>
      {failed && (
        <p role="alert" className={css.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </div>
  )
}

/** From here on a hand is lost between two pictures. */
const TOO_SLOW_MS = 150

function Camera() {
  const t = useT()
  const { phase, failed, hands, speed } = useHands()
  const { deviceId, confidence, update } = useHandSettings()
  const { value: model } = handModel.useLoaded()
  const missing = model?.installed === false
  const on = phase === 'on'
  const cameras = useCameras(on)
  return (
    <Panel title={t.hands.camera}>
      {missing ? <Missing model={model} /> : <Preview />}
      <div className={own.line}>
        <Button
          icon={phase === 'off' ? 'camera' : 'stop'}
          active={on}
          disabled={missing}
          onClick={() => (phase === 'off' ? void startHands() : stopHands())}
        >
          {phase === 'off' ? t.hands.on : t.hands.off}
        </Button>
        <p role="status">
          {phase === 'asking' && t.hands.asking}
          {phase === 'loading' && t.hands.loading}
          {on && (hands ? t.hands.seen(hands) : t.hands.none)}
        </p>
      </div>
      {failed && !(failed === 'model_missing' && missing) && (
        <p role="alert" className={css.failed}>
          {t.hands.troubles[failed]}
        </p>
      )}
      {on && speed && <p className={css.muted}>{t.hands.speed(speed.pictures, speed.delay)}</p>}
      {on && speed && speed.delay > TOO_SLOW_MS && <p>{t.hands.slow}</p>}
      <label className={own.device}>
        <span>{t.hands.device}</span>
        <Select
          value={deviceId ?? ''}
          onChange={(e) => {
            update({ deviceId: e.target.value || null })
            void restartHands()
          }}
        >
          <option value="">{t.hands.deviceDefault}</option>
          {cameras.map((camera) => (
            <option key={camera.deviceId} value={camera.deviceId}>
              {camera.label}
            </option>
          ))}
        </Select>
      </label>
      {cameras.length === 0 && <p className={css.muted}>{t.hands.deviceHidden}</p>}
      <Slider
        label={t.hands.confidence}
        hint={t.hands.confidenceHint}
        value={confidence}
        range={RANGES.confidence}
        step={0.05}
        shown={`${Math.round(confidence * 100)} %`}
        onChange={(value) => update({ confidence: value })}
        onDone={() => void restartHands()}
      />
    </Panel>
  )
}

function Mouse() {
  const t = useT()
  const f = useFormats()
  const on = useHands((s) => s.phase === 'on')
  const onlyHere = useHands((s) => s.onlyHere)
  const { mouse, everywhere, reach, calm, still, pinch, grab, update, reset } = useHandSettings()
  const [adapting, setAdapting] = useState(false)
  const finish = useCallback((worked: boolean) => {
    setAdapting(false)
    if (worked) say(t.hands.calibration.done)
  }, [t])
  const { sliders } = t.hands
  return (
    <Panel title={t.hands.mouse}>
      <div className={css.row}>
        <div>
          <h3>{t.hands.mouseOn}</h3>
          <p className={css.muted}>{t.hands.mouseHint}</p>
        </div>
        <Switch label={t.hands.mouseOn} checked={mouse} onChange={(value) => update({ mouse: value })} />
      </div>
      {mouse && (
        <div className={css.row}>
          <div>
            <h3>{t.hands.everywhere}</h3>
            <p className={css.muted}>{t.hands.everywhereHint}</p>
            {everywhere && onlyHere && <p role="status">{t.hands.onlyHere}</p>}
          </div>
          <Switch
            label={t.hands.everywhere}
            checked={everywhere}
            onChange={(value) => {
              update({ everywhere: value })
              // Perhaps it works by now.
              useHands.setState({ onlyHere: false })
            }}
          />
        </div>
      )}
      <div className={css.actions}>
        <Button icon="gesture" disabled={!on} onClick={() => setAdapting(true)}>
          {t.hands.calibrate}
        </Button>
        <Button quiet onClick={reset}>
          {t.hands.reset}
        </Button>
      </div>
      {!on && <p className={`${css.muted} ${own.later}`}>{t.hands.calibrateLater}</p>}
      <Slider {...sliders.reach} value={reach} range={RANGES.reach} step={0.05} shown={`${f.number(Math.round(reach * 100))} %`} onChange={(value) => update({ reach: value })} />
      <Slider {...sliders.calm} value={calm} range={RANGES.calm} step={0.05} shown={`${Math.round(calm * 100)} %`} onChange={(value) => update({ calm: value })} />
      <Slider {...sliders.still} value={still} range={RANGES.still} step={0.001} shown={`${f.number(Math.round(still * 1000) / 10)} %`} onChange={(value) => update({ still: value })} />
      <Slider {...sliders.pinch} value={pinch} range={RANGES.pinch} step={0.01} shown={`${Math.round(pinch * 100)} %`} onChange={(value) => update({ pinch: value })} />
      <Slider {...sliders.grab} value={grab} range={RANGES.grab} step={0.01} shown={`${Math.round(grab * 100)} %`} onChange={(value) => update({ grab: value })} />
      {adapting && on && <Calibration onDone={finish} />}
    </Panel>
  )
}

function Signs() {
  const t = useT()
  const f = useFormats()
  const { held, done } = useHands()
  const { actions, dwell, swipe, mouse, everywhere, update } = useHandSettings()
  const { sliders } = t.hands
  return (
    <Panel title={t.hands.signs}>
      <ul className={own.signs}>
        {GESTURES.map((gesture) => (
          <li key={gesture}>
            <i aria-hidden="true" data-lit={held === gesture || done?.gesture === gesture || undefined} />
            <div>
              <h3>{t.hands.gestures[gesture].name}</h3>
              <p className={css.muted}>{t.hands.gestures[gesture].how}</p>
            </div>
            <Select
              aria-label={t.hands.does(t.hands.gestures[gesture].name)}
              value={actions[gesture]}
              onChange={(e) => update({ actions: { ...actions, [gesture]: e.target.value as HandAction } })}
            >
              {HAND_ACTIONS.map((action) => (
                <option key={action} value={action}>
                  {t.hands.actions[action]}
                </option>
              ))}
            </Select>
          </li>
        ))}
      </ul>
      {mouse && everywhere && <p className={css.muted}>{t.hands.signsElsewhere}</p>}
      <p className={css.muted}>{t.hands.both}</p>
      <Slider {...sliders.dwell} value={dwell} range={RANGES.dwell} step={50} shown={t.hands.seconds(f.number(dwell / 1000))} onChange={(value) => update({ dwell: value })} />
      <Slider {...sliders.swipe} value={swipe} range={RANGES.swipe} step={0.01} shown={`${Math.round(swipe * 100)} %`} onChange={(value) => update({ swipe: value })} />
    </Panel>
  )
}

/** What happens to the pictures, and the file that finds hands in them. */
function Privacy() {
  const t = useT()
  const f = useFormats()
  const model = handModel.use((s) => s.value)
  const real = useHandSettings((s) => s.mouse && s.everywhere)
  const { busy, failed, act } = useAct()
  return (
    <Panel title={t.hands.privacy}>
      <ul className={css.list}>
        {[...t.hands.privacyList, ...(real ? t.hands.privacyEverywhere : t.hands.privacyHere)].map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      {model?.installed && (
        <div className={own.kept}>
          <p className={css.muted}>
            {t.hands.model.kept} {f.size(model.size)}, {model.source}.
          </p>
          <Button
            quiet
            icon="trash"
            disabled={busy}
            onClick={() => {
              stopHands()
              void act(() => handModel.alter(api.removeHandModel()))
            }}
          >
            {t.hands.model.remove}
          </Button>
        </div>
      )}
      {failed && (
        <p role="alert" className={css.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </Panel>
  )
}

export function GesturePage() {
  const t = useT()
  return (
    <Page title={t.nav.gesture} lead={t.hands.lead} wide>
      <div className={css.columns}>
        <div className={css.stack}>
          <Camera />
          <Panel title={t.hands.practice}>
            <Practice />
          </Panel>
          <Privacy />
        </div>
        <div className={css.stack}>
          <Mouse />
          <Face />
          <Signs />
        </div>
      </div>
    </Page>
  )
}
