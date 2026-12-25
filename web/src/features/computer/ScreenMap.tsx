import type { CSSProperties } from 'react'
import type { DesktopState, DesktopWindow } from '../../api/client'
import { Icon } from '../../design/Icon'
import { useT } from '../../i18n'
import css from './Computer.module.css'

/** How carefully the assistant uses a program: full, half, hollow, and closed for what only the user sees. */
export function Care({ care }: { care: DesktopWindow['care'] }) {
  if (care === 'hidden') return <Icon name="lock" size={15} />
  return <i className={css.care} data-care={care} aria-hidden="true" />
}

/**
 * The screen, drawn to scale, with every window where it is. It is for the eye and the mouse: the list below it has
 * the same windows for the keyboard and for screen readers.
 */
export function ScreenMap({
  state,
  chosen,
  onChoose,
}: {
  state: DesktopState
  chosen: number | null
  onChoose: (id: number) => void
}) {
  const t = useT()
  const part = (value: number, whole: number) => `${(value / whole) * 100}%`
  const there = state.windows.filter((window) => !window.hidden)
  return (
    <div className={css.map} style={{ '--shape': `${state.width} / ${state.height}` } as CSSProperties} aria-hidden="true">
      {there.length === 0 && <p>{t.desktop.empty}</p>}
      {there.map((window, i) => (
        <button
          key={window.id}
          type="button"
          tabIndex={-1}
          data-care={window.care}
          data-chosen={window.id === chosen || undefined}
          onClick={() => onChoose(window.id)}
          style={{
            left: part(window.x, state.width),
            top: part(window.y, state.height),
            width: part(window.width, state.width),
            height: part(window.height, state.height),
            zIndex: there.length - i,
          }}
        >
          <Care care={window.care} />
          <span>{window.program}</span>
        </button>
      ))}
    </div>
  )
}
