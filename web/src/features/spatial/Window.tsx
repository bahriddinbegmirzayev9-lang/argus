import { useId, useRef, type CSSProperties, type KeyboardEvent, type PointerEvent } from 'react'
import { say } from '../../app/ui'
import { followPress } from '../../design/drag'
import { IconButton } from '../../design/controls'
import { Icon, type IconName } from '../../design/Icon'
import { useT } from '../../i18n'
import { close, front, LEAST, place, useSpace, type SpaceItem, type SpaceKind } from '../../state/space'
import { depth, EDGES, inside, moved, stretched, type Edge, type Guides, type Point, type Rect, type Size } from './geometry'
import { Inside, Tools, useTitle } from './Panels'
import css from './Spatial.module.css'

export const ICONS: Record<SpaceKind, IconName> = {
  core: 'home',
  talk: 'conversations',
  now: 'command',
  note: 'edit',
  source: 'learning',
  body: 'spatial',
}
const ARROWS: Partial<Record<string, Point>> = {
  ArrowLeft: { x: -1, y: 0 },
  ArrowRight: { x: 1, y: 0 },
  ArrowUp: { x: 0, y: -1 },
  ArrowDown: { x: 0, y: 1 },
}

/** Closes something. Whoever did it by accident can have it back, with all that was in it. */
export function useClose() {
  const t = useT()
  return (item: SpaceItem) => {
    const back = close(item.id)
    say(t.space.closed(t.space.kinds[item.kind]), { label: t.space.back, run: back })
  }
}

/** One thing in the space: it can be taken at its head and pulled at its edges. */
export function Window({
  item,
  level,
  area,
  onGuides,
}: {
  item: SpaceItem
  /** What has a higher one lies above. */
  level: number
  area: Size
  onGuides: (guides: Guides | null) => void
}) {
  const t = useT()
  const hint = useId()
  const title = useTitle(item)
  const active = useSpace((s) => s.active === item.id)
  const frame = useRef<HTMLElement>(null)
  const shut = useClose()
  const least = LEAST[item.kind]
  const { turn, back } = depth(item, area)

  /** Counts from where it was taken, so that coming to rest somewhere never holds it there. */
  const follow = (press: PointerEvent, change: (from: Rect, by: Point) => Rect) => {
    if (press.button !== 0) return
    front(item.id)
    const from: Rect = { x: item.x, y: item.y, w: item.w, h: item.h }
    const by = { x: 0, y: 0 }
    const held = (on: boolean) => frame.current?.toggleAttribute('data-held', on)
    held(true)
    followPress(press, {
      move: (step) => {
        by.x += step.x
        by.y += step.y
        place(item.id, change(from, by), area)
      },
      end: (kept) => {
        held(false)
        onGuides(null)
        if (!kept) place(item.id, from, area)
      },
    })
  }
  const others = () => useSpace.getState().items.filter((other) => other.id !== item.id)
  const move = (press: PointerEvent) =>
    follow(press, (from, by) => {
      const { rect, guides } = moved(from, by, area, others())
      onGuides(guides)
      return rect
    })
  const pull = (edge: Edge) => (press: PointerEvent) => follow(press, (from, by) => stretched(from, edge, by, area, least))

  const byKey = (e: KeyboardEvent) => {
    const way = ARROWS[e.key]
    if (e.key === 'Delete' && item.kind !== 'core') {
      e.preventDefault()
      shut(item)
    } else if (way && !e.ctrlKey && !e.metaKey) {
      e.preventDefault()
      const step = e.altKey ? 1 : 16
      const by = { x: way.x * step, y: way.y * step }
      const { x, y, w, h } = item
      place(item.id, e.shiftKey ? stretched(item, 'se', by, area, least) : inside({ x: x + by.x, y: y + by.y, w, h }, area, least), area)
    }
  }

  return (
    <section
      ref={frame}
      className={item.kind === 'core' ? css.window : `${css.window} glass`}
      data-kind={item.kind}
      data-active={active || undefined}
      aria-label={title}
      style={
        {
          width: item.w,
          height: item.h,
          translate: `${item.x}px ${item.y}px`,
          zIndex: level,
          '--turn': `${turn}deg`,
          '--back': `${-back}px`,
          '--below': `${area.h - item.y - item.h}px`,
        } as CSSProperties
      }
      onPointerDownCapture={() => front(item.id)}
      onFocusCapture={() => front(item.id)}
    >
      <header>
        <button type="button" className={css.handle} data-grab aria-describedby={hint} onPointerDown={move} onKeyDown={byKey}>
          <Icon name={ICONS[item.kind]} size={18} />
          <span>{title}</span>
        </button>
        <span id={hint} hidden>
          {item.kind === 'core' ? t.space.coreHandle : t.space.handle}
        </span>
        <Tools item={item} />
        {item.kind !== 'core' && <IconButton icon="close" label={t.space.close(title)} onClick={() => shut(item)} />}
      </header>
      <div className={css.content}>
        <Inside item={item} />
      </div>
      {EDGES.map((edge) => (
        <i key={edge} data-edge={edge} data-grab aria-hidden="true" onPointerDown={pull(edge)} />
      ))}
    </section>
  )
}
