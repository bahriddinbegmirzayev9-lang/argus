import { useLayoutEffect, useRef } from 'react'
import { followPress } from '../design/drag'
import { CoreFallback } from './CoreFallback'
import css from './CoreStage.module.css'
import { useFlat } from './flat'
import { stage } from './stage'

/** The place the core fills. Dragging it turns the core, unless it is flat. */
export function CoreSpace({ label, className = '' }: { label: string; className?: string }) {
  const ref = useRef<HTMLDivElement>(null)
  const flat = useFlat()
  useLayoutEffect(() => {
    stage.anchor = ref.current
    return () => {
      stage.anchor = null
      stage.drag.held = false
    }
  }, [])
  return (
    <div
      ref={ref}
      role="img"
      aria-label={label}
      className={`${css.space} ${className}`}
      data-flat={flat || undefined}
      data-grab={!flat || undefined}
      onPointerDown={(e) => {
        if (e.button !== 0 || flat) return
        stage.drag.held = true
        followPress(e, {
          move: (by) => {
            stage.drag.dx += by.x
            stage.drag.dy += by.y
          },
          end: () => (stage.drag.held = false),
        })
      }}
    >
      {flat && <CoreFallback />}
    </div>
  )
}
