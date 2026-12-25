import { api } from '../../api/client'
import { Button, Switch } from '../../design/controls'
import { restartHands } from '../../hands/tracker'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { faceModel, useFace } from '../../state/face'
import { useHands, useHandSettings } from '../../state/hands'
import { useAct } from '../../state/useAct'
import { Panel } from '../Page'
import css from '../page.module.css'
import own from './Gesture.module.css'

/** As far as this from the middle of the picture, in degrees, the point reaches the edge. */
const EDGE = 45

/** What is seen now: a point where the user looks, and the same in words. */
function Now() {
  const t = useT()
  const on = useHands((s) => s.phase === 'on')
  const { faces, looking, gaze, broken } = useFace()
  const place = (angle: number) => `${50 + (Math.max(-EDGE, Math.min(EDGE, angle)) / EDGE) * 44}%`
  return (
    <div className={own.gaze}>
      <span aria-hidden="true">
        {/* As in a mirror: what is left for the camera is right for the user. */}
        {on && gaze && <i data-here={looking || undefined} style={{ left: place(-gaze.x), top: place(-gaze.y) }} />}
      </span>
      <p role="status">
        {!on ? t.face.cameraOff : broken ? t.face.broken : faces === 0 ? t.face.nobody : `${looking ? t.face.here : t.face.away}${faces > 1 ? ` ${t.face.several}` : ''}`}
      </p>
    </div>
  )
}

/** Following the face. Nobody is recognised by it. */
export function Face() {
  const t = useT()
  const f = useFormats()
  const { value: model } = faceModel.useLoaded()
  const { face, onlyLooking, update } = useHandSettings()
  const { busy, failed, act } = useAct()
  const follow = (on: boolean) => {
    update({ face: on })
    void restartHands()
  }
  return (
    <Panel title={t.face.title}>
      <p className={css.muted}>{t.face.lead}</p>
      {model && !model.installed && (
        <div className={own.missing}>
          <p>{t.face.text}</p>
          <p className="reading">
            {model.name}, {f.size(model.size)}, {model.source}
          </p>
          <Button icon="download" disabled={busy} onClick={() => void act(() => faceModel.alter(api.installFaceModel()))}>
            {busy ? t.hands.model.getting : t.face.get}
          </Button>
        </div>
      )}
      {model?.installed && (
        <>
          <div className={css.row}>
            <div>
              <h3 id="face-on">{t.face.on}</h3>
              <p className={css.muted}>{t.face.onHint}</p>
            </div>
            <Switch labelledBy="face-on" checked={face} onChange={follow} />
          </div>
          {face && (
            <>
              <Now />
              <div className={css.row}>
                <div>
                  <h3 id="face-voice">{t.face.onlyLooking}</h3>
                  <p className={css.muted}>{t.face.onlyLookingHint}</p>
                </div>
                <Switch labelledBy="face-voice" checked={onlyLooking} onChange={(on) => update({ onlyLooking: on })} />
              </div>
            </>
          )}
          <div className={own.kept}>
            <p className={css.muted}>
              {t.face.kept} {f.size(model.size)}, {model.source}.
            </p>
            <Button
              quiet
              icon="trash"
              disabled={busy}
              onClick={() => {
                follow(false)
                void act(() => faceModel.alter(api.removeFaceModel()))
              }}
            >
              {t.face.remove}
            </Button>
          </div>
        </>
      )}
      {failed && (
        <p role="alert" className={css.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </Panel>
  )
}
