import { Component, lazy, Suspense, useEffect, useState, type ReactNode } from 'react'
import { useSettings } from '../state/settings'
import { useTelemetry } from '../state/telemetry'
import { CoreFallback } from './CoreFallback'
import css from './CoreStage.module.css'
import { detectGpu, isSoftware } from './gpu'
import { initialTier, type Tier } from './quality'
import { stage, type View } from './stage'

// Three.js is most of the download, so the interface appears without waiting for it.
const CoreCanvas = lazy(() => import('./CoreCanvas'))

class CanvasBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false }
  static getDerivedStateFromError = () => ({ failed: true })
  override componentDidCatch(error: unknown) {
    console.error('The 3D core stopped:', error)
    useTelemetry.getState().report({ webglFailed: true, fps: null })
  }
  override render() {
    return this.state.failed ? null : this.props.children
  }
}

/** The core lives behind every section, so moving between them never restarts it. */
export function CoreStage({ view, reducedMotion }: { view: View; reducedMotion: boolean }) {
  const [gpu] = useState(detectGpu)
  const [measured, setMeasured] = useState<Tier>(() => initialTier(gpu ?? null))
  const choice = useSettings((s) => s.quality)
  const failed = useTelemetry((s) => s.webglFailed)
  // See `useFlat`, which only knows it after the first drawing.
  const spared = choice === 'auto' && isSoftware(gpu)
  const tier = choice === 'auto' ? measured : choice

  useEffect(() => {
    useTelemetry.getState().report(gpu === undefined ? { webglFailed: true, gpu: null } : { gpu, tier })
  }, [gpu, tier])

  useEffect(() => {
    const move = (e: PointerEvent) => {
      if (e.pointerType !== 'mouse') return
      stage.pointer.x = (e.clientX / window.innerWidth) * 2 - 1
      stage.pointer.y = 1 - (e.clientY / window.innerHeight) * 2
    }
    window.addEventListener('pointermove', move, { passive: true })
    return () => window.removeEventListener('pointermove', move)
  }, [])

  return (
    <div className={css.stage} data-view={view} aria-hidden="true">
      {gpu !== undefined && !spared && (
        <CanvasBoundary>
          <Suspense fallback={null}>
            <div className={css.canvas} hidden={failed}>
              <CoreCanvas
                tier={tier}
                view={view}
                reducedMotion={reducedMotion}
                // A tier the user picked is respected even when it is slow.
                onSlow={(next) => choice === 'auto' && setMeasured(next)}
              />
            </div>
          </Suspense>
        </CanvasBoundary>
      )}
      {/* On the start page and beside a conversation it is drawn in its place there, see CoreSpace. */}
      {(failed || spared) && view === 'away' && (
        <div className={css.corner}>
          <CoreFallback />
        </div>
      )}
    </div>
  )
}
