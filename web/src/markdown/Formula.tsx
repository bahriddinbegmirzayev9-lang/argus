import { useLayoutEffect, useRef } from 'react'
import css from './markdown.module.css'

let loaded: typeof import('./katex') | null = null

/**
 * A formula. KaTeX builds the elements itself, so React must not own anything inside. Until it is
 * loaded, while the formula is still being written, and if it has a mistake, its source is shown.
 */
export function Formula({ tex, display, open }: { tex: string; display: boolean; open: boolean }) {
  const ref = useRef<HTMLSpanElement>(null)
  useLayoutEffect(() => {
    const target = ref.current
    if (!target) return
    const source = () => {
      target.textContent = tex
      target.dataset.source = 'true'
    }
    const draw = () => {
      delete target.dataset.source
      if (!loaded?.draw(target, tex, display)) source()
    }
    if (open) return source()
    if (loaded) return draw()
    source()
    let current = true
    import('./katex').then(
      (module) => {
        loaded = module
        if (current) draw()
      },
      () => undefined, // The source stays on screen.
    )
    return () => {
      current = false
    }
  }, [tex, display, open])
  return <span ref={ref} className={css.formula} data-display={display || undefined} />
}
