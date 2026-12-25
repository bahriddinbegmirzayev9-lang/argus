import { lazy, Suspense, useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import type { Body, ErrorCode } from '../../api/client'
import { api } from '../../api/client'
import { Confirm } from '../../design/Confirm'
import { Choice, IconButton, Popover } from '../../design/controls'
import { followPress } from '../../design/drag'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { alter, bodies, FRESH, type ItemOf } from '../../state/space'
import { useTelemetry } from '../../state/telemetry'
import { useAct } from '../../state/useAct'
import { between } from './geometry'
import { FORMULAS, SHAPES } from './shapes'
import css from './Spatial.module.css'

// Both need the part that calculates in three dimensions, which is large.
const BodyCanvas = lazy(() => import('./BodyCanvas'))
const FlatSolid = lazy(() => import('./FlatSolid'))

type BodyItem = ItemOf<'body'>

const [SMALLEST, LARGEST] = [0.35, 5]
/** How far it turns with a pixel, and with a press of a key. */
const PER_PIXEL = 0.009
const PER_KEY = Math.PI / 24

const exact = (value: number) => Math.round(value * 1e4) / 1e4
/** From above to below, but never upside down, and any number of times around its own axis. */
const turnBy = (item: BodyItem, yaw: number, pitch: number) =>
  alter<'body'>(item, (now) => ({
    yaw: exact((now.yaw + yaw) % (2 * Math.PI)),
    pitch: exact(between(now.pitch + pitch, -Math.PI / 2, Math.PI / 2)),
  }))
export const zoomTo = (item: BodyItem, change: (zoom: number) => number, roll?: number) =>
  alter<'body'>(item, (now) => ({ zoom: exact(between(change(now.zoom), SMALLEST, LARGEST)), roll: exact(roll ?? now.roll) }))
const reset = (item: BodyItem) => {
  const { yaw, pitch, roll, zoom } = FRESH.body()
  alter<'body'>(item, () => ({ yaw, pitch, roll, zoom }))
}

const KEYS: Partial<Record<string, (item: BodyItem) => void>> = {
  ArrowLeft: (item) => turnBy(item, -PER_KEY, 0),
  ArrowRight: (item) => turnBy(item, PER_KEY, 0),
  ArrowUp: (item) => turnBy(item, 0, -PER_KEY),
  ArrowDown: (item) => turnBy(item, 0, PER_KEY),
  '+': (item) => zoomTo(item, (zoom) => zoom * 1.15),
  '=': (item) => zoomTo(item, (zoom) => zoom * 1.15),
  '-': (item) => zoomTo(item, (zoom) => zoom / 1.15),
  Home: reset,
}

/** Something to turn and to look at from every side. */
export function BodyPanel({ item }: { item: BodyItem }) {
  const t = useT()
  const f = useFormats()
  const hint = useId()
  const view = useRef<HTMLDivElement>(null)
  const flat = useTelemetry((s) => s.webglFailed)
  const { value, failed } = bodies.useLoaded()
  const [broken, setBroken] = useState<{ id: string; code: ErrorCode } | null>(null)
  const { id, body_id: wanted, shape } = item
  const body = value?.find((one) => one.id === wanted) ?? null

  const onFailed = useCallback((code: ErrorCode) => wanted && setBroken({ id: wanted, code }), [wanted])
  // React listens to the wheel without being able to stop it, and with Ctrl the whole page would be enlarged.
  useEffect(() => {
    const element = view.current
    if (!element) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const by = e.deltaMode ? e.deltaY * 24 : e.deltaY
      zoomTo({ id } as BodyItem, (zoom) => zoom * Math.exp(-by * (e.ctrlKey ? 0.01 : 0.0012)))
    }
    element.addEventListener('wheel', onWheel, { passive: false })
    return () => element.removeEventListener('wheel', onWheel)
  }, [id])

  const trouble = wanted
    ? broken?.id === wanted
      ? errorText(t, broken.code)
      : value && !body
        ? t.space.bodyGone
        : failed && !value
          ? errorText(t, failed)
          : flat
            ? t.space.needsWebgl
            : null
    : null
  const onKeyDown = (e: KeyboardEvent) => {
    const act = !e.ctrlKey && !e.metaKey && !e.altKey && KEYS[e.key]
    if (!act) return
    e.preventDefault()
    act(item)
  }
  return (
    <div className={css.body}>
      <div
        ref={view}
        className={css.view}
        role="application"
        aria-label={body?.name ?? t.space.shapes[shape]}
        aria-describedby={hint}
        tabIndex={0}
        data-grab
        onPointerDown={(e) => followPress(e, { move: (by) => turnBy(item, by.x * PER_PIXEL, by.y * PER_PIXEL) })}
        onDoubleClick={() => reset(item)}
        onKeyDown={onKeyDown}
      >
        {trouble ? (
          <p role="alert">{trouble}</p>
        ) : (
          (!wanted || body) && (
            <Suspense fallback={null}>{flat ? <FlatSolid item={item} /> : <BodyCanvas item={item} body={body} onFailed={onFailed} />}</Suspense>
          )
        )}
      </div>
      <p id={hint} hidden>
        {t.space.bodyHint}
      </p>
      <footer>
        {wanted ? (
          body && <span>{f.size(body.size)}</span>
        ) : (
          <span className="reading">
            {FORMULAS[shape].map((formula) => (
              <span key={formula}>{formula}</span>
            ))}
          </span>
        )}
        <IconButton icon="undo" label={t.space.bodyReset} onClick={() => reset(item)} />
      </footer>
    </div>
  )
}

/** What a body panel shows: a solid from the school books, or a file of the user's. */
export function BodyTools({ item }: { item: BodyItem }) {
  const t = useT()
  const f = useFormats()
  const all = bodies.useLoaded().value
  const picker = useRef<HTMLInputElement>(null)
  const { busy, failed, act } = useAct()
  const [removing, setRemoving] = useState<Body | null>(null)
  const add = (file: File | undefined) =>
    file &&
    void act(async () => {
      const body = await bodies.alter(api.addBody(file))
      alter<'body'>(item, () => ({ body_id: body.id }))
      reset(item)
    })
  return (
    <>
      <Popover label={t.space.bodyChoose} button={(opens) => <IconButton icon="words" label={t.space.bodyChoose} {...opens} />}>
        {(close) => (
          <div className={css.menu}>
            {SHAPES.map((shape) => (
              <Choice
                key={shape}
                icon={!item.body_id && item.shape === shape ? 'check' : 'spatial'}
                onClick={() => {
                  alter<'body'>(item, () => ({ shape, body_id: null }))
                  close()
                }}
              >
                {t.space.shapes[shape]}
              </Choice>
            ))}
            <p>{t.space.ownBodies}</p>
            {all?.map((body) => (
              <div key={body.id}>
                <Choice
                  icon={item.body_id === body.id ? 'check' : 'file'}
                  onClick={() => {
                    alter<'body'>(item, () => ({ body_id: body.id }))
                    close()
                  }}
                >
                  {body.name}
                  <small>{f.size(body.size)}</small>
                </Choice>
                <IconButton
                  icon="trash"
                  label={t.space.bodyRemove(body.name)}
                  onClick={() => {
                    close()
                    setRemoving(body)
                  }}
                />
              </div>
            ))}
            <Choice icon="upload" disabled={busy} onClick={() => picker.current?.click()}>
              {t.space.bodyAdd}
            </Choice>
            {failed && <p role="alert">{errorText(t, failed)}</p>}
          </div>
        )}
      </Popover>
      <input
        ref={picker}
        type="file"
        hidden
        accept=".stl,.obj,.glb"
        aria-label={t.space.bodyAdd}
        onChange={(e) => {
          add(e.target.files?.[0])
          e.target.value = ''
        }}
      />
      <Confirm
        open={removing !== null}
        title={t.space.bodyRemoveTitle}
        action={t.space.bodyRemoveAction}
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          if (removing) await bodies.alter(api.removeBody(removing.id))
        }}
      >
        <p>{removing && t.space.bodyRemoveHint(removing.name)}</p>
      </Confirm>
    </>
  )
}
