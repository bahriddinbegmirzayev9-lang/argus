import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import { onGrip, turnCore } from '../../app/HandLayer'
import { useMediaQuery, useReducedMotion } from '../../app/hooks'
import { CoreSpace } from '../../core3d/CoreSpace'
import { stage } from '../../core3d/stage'
import { IconButton } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { useT } from '../../i18n'
import { selectShown, useAssistant } from '../../state/assistant'
import { begin, front, LEAST, place, placed, rectOf, useSpace, type SpaceItem, type SpaceKind } from '../../state/space'
import { Bar } from './Bar'
import { zoomTo } from './BodyPanel'
import { Ecliptic } from './Ecliptic'
import { pulled, type Guides, type Size } from './geometry'
import { Inside, Tools, useTitle } from './Panels'
import css from './Spatial.module.css'
import { ICONS, useClose, Window } from './Window'

/** What a first arrangement is made for when it is made on a phone, where only one thing is seen at a time. */
const DESK: Size = { w: 1200, h: 700 }
/** The order in which the keyboard and people who listen to the page go through it. */
const ORDER: readonly SpaceKind[] = ['core', 'talk', 'now', 'source', 'note', 'body']
const inOrder = (items: readonly SpaceItem[]) =>
  [...items].sort((a, b) => ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind) || (a.id < b.id ? -1 : 1))

/** The room for everything, measured. Null before it is known. */
function useRoom() {
  const ref = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState<Size | null>(null)
  useLayoutEffect(() => {
    const element = ref.current
    if (!element) return
    const measure = () => {
      const { clientWidth: w, clientHeight: h } = element
      if (w > 0 && h > 0) setSize((now) => (now?.w === w && now.h === h ? now : { w, h }))
    }
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(element)
    return () => watch.disconnect()
  }, [])
  return [ref, size] as const
}

/** Two hands take what is in use: they turn and enlarge a 3D object, and move everything else. */
function useBothHands(size: Size | null) {
  useEffect(() => {
    if (!size) return
    let held: SpaceItem | undefined
    return onGrip((grip) => {
      const { phase, scale, turn, by } = grip
      if (phase === 'start') {
        const { items, active, area } = useSpace.getState()
        const now = placed({ items, area }, size)
        held = now.find((item) => item.id === active) ?? now.find((item) => item.kind === 'core')
      }
      if (!held) return turnCore(grip)
      const { id, kind } = held
      // The core itself turns with them, and swings back.
      if (kind === 'core') stage.grip = { scale: 1, turn: phase === 'end' ? 0 : -turn }
      // Everything else stays as they have left it.
      if (phase === 'end') return
      if (kind === 'body') {
        const { zoom, roll } = held
        zoomTo(held, () => zoom * scale, roll - turn)
      } else place(id, pulled(rectOf(held), scale, { x: by.x * window.innerWidth, y: by.y * window.innerHeight }, size, LEAST[kind]), size)
    })
  }, [size])
}

/** With a mouse, the space is seen a little from where the pointer is. */
const look = (e: PointerEvent<HTMLDivElement>) => {
  if (e.pointerType !== 'mouse' || e.buttons) return
  const { left, top, width, height } = e.currentTarget.getBoundingClientRect()
  const [x, y] = [(e.clientX - left) / width - 0.5, (e.clientY - top) / height - 0.5]
  e.currentTarget.style.perspectiveOrigin = `${(50 + x * 26).toFixed(1)}% ${(46 + y * 18).toFixed(1)}%`
}

function Space({ size, still }: { size: Size; still: boolean }) {
  const { items, area, active } = useSpace()
  const settling = useSpace((s) => s.settling)
  const [guides, setGuides] = useState<Guides | null>(null)
  const seen = useMemo(() => placed({ items, area }, size), [items, area, size])
  const core = seen.find((item) => item.kind === 'core')
  return (
    <div className={css.space} data-settling={settling || undefined} onPointerMove={still ? undefined : look}>
      <Ecliptic core={core ?? null} items={seen} active={active} area={size} guides={guides} />
      {inOrder(seen).map((item) => (
        // The core is drawn behind the page, so nothing can lie beneath it.
        <Window key={item.id} item={item} level={item.kind === 'core' ? 0 : seen.indexOf(item) + 1} area={size} onGuides={setGuides} />
      ))}
    </div>
  )
}

function Tab({ item, chosen }: { item: SpaceItem; chosen: boolean }) {
  const title = useTitle(item)
  return (
    <button type="button" role="tab" aria-selected={chosen} aria-controls="space-one" onClick={() => front(item.id)}>
      <Icon name={ICONS[item.kind]} size={18} />
      <span>{title}</span>
    </button>
  )
}

/** On a phone there is room for one thing. The arrangement stays as it is for a larger screen. */
function OneAtATime() {
  const t = useT()
  const { items, active } = useSpace()
  const shut = useClose()
  const rest = inOrder(items).filter((item) => item.kind !== 'core')
  const one = rest.find((item) => item.id === active) ?? rest[0]
  const title = useTitle(one ?? items[0] ?? NOTHING)
  if (!one) return <p className={css.nothing}>{t.space.nothing}</p>
  return (
    <>
      <div role="tablist" aria-label={t.space.panels} className={css.tabs}>
        {rest.map((item) => (
          <Tab key={item.id} item={item} chosen={item === one} />
        ))}
      </div>
      <section id="space-one" role="tabpanel" aria-label={title} className={`${css.one} glass`} data-kind={one.kind}>
        <header>
          <strong>{title}</strong>
          <Tools item={one} />
          <IconButton icon="close" label={t.space.close(title)} onClick={() => shut(one)} />
        </header>
        <div className={css.content}>
          <Inside key={one.id} item={one} />
        </div>
      </section>
    </>
  )
}
const NOTHING: SpaceItem = { kind: 'now', id: 'nothing', x: 0, y: 0, w: 1, h: 1 }

/** Panels around the core that stand where the user puts them. */
export function SpatialPage() {
  const t = useT()
  const phone = useMediaQuery('(max-width: 760px)')
  const still = useReducedMotion()
  const shown = useAssistant(selectShown)
  const [room, size] = useRoom()
  const first = useSpace((s) => s.area === null)
  useBothHands(phone ? null : size)
  useEffect(() => {
    if (first && size) begin('talk', phone ? DESK : size)
  }, [first, size, phone])
  return (
    <div className={css.page} data-phone={phone || undefined}>
      <Bar size={phone || !size ? DESK : size} phone={phone}>
        {phone && <CoreSpace label={t.home.coreLabel(t.states[shown])} className={css.avatar} />}
      </Bar>
      <div ref={room} className={css.room}>
        {!first && size && (phone ? <OneAtATime /> : <Space size={size} still={still} />)}
      </div>
    </div>
  )
}
