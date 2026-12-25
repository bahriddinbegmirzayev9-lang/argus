import { Canvas, useThree } from '@react-three/fiber'
import { Bloom, EffectComposer, ToneMapping } from '@react-three/postprocessing'
import { ToneMappingMode } from 'postprocessing'
import { useEffect, useMemo, useRef } from 'react'
import { ACESFilmicToneMapping, type PerspectiveCamera } from 'three'
import { levels } from '../audio/levels'
import { flow } from '../chat/flow'
import { selectShown, useAssistant } from '../state/assistant'
import { useTelemetry } from '../state/telemetry'
import { approach, CORE_EXTENT, CoreEngine } from './engine'
import { adaptTier, TIER_SETTINGS, WINDOW, type Tier } from './quality'
import { placement, stage, type View } from './stage'

const FOV = 26
const DISTANCE = 11

/** Highest frame rates worth drawing. A half and a third of 144 Hz pace evenly on this display. */
const FPS = { home: 72, beside: 48, away: 24 }
const FPS_CALM = 30

interface Props {
  tier: Tier
  view: View
  reducedMotion: boolean
  onSlow: (tier: Tier) => void
}

function Driver({ tier, view, reducedMotion, onSlow }: Props) {
  const { advance, scene, camera, gl } = useThree()
  const engine = useMemo(() => new CoreEngine(TIER_SETTINGS[tier]), [tier])
  // The loop reads the latest props without being restarted by them.
  const live = useRef({ view, reducedMotion, onSlow })
  useEffect(() => {
    live.current = { view, reducedMotion, onSlow }
  }, [view, reducedMotion, onSlow])

  useEffect(() => {
    scene.add(engine.background, engine.group)
    const { report } = useTelemetry.getState()
    let id = 0
    let last = 0
    let placed = false
    let samples: number[] = []
    let frames = 0
    let countedFrom = 0

    const frame = (now: number) => {
      id = requestAnimationFrame(frame)
      const { view, reducedMotion, onSlow } = live.current
      const cap = reducedMotion ? Math.min(FPS_CALM, FPS[view]) : FPS[view]
      const elapsed = now - last
      if (last && elapsed < 1000 / cap - 1.5) return
      last = now
      // After a hidden tab or a long stall, carry on instead of leaping ahead.
      const dt = Math.min(elapsed / 1000, 0.1)

      const { width, height } = gl.domElement.getBoundingClientRect()
      if (width === 0 || height === 0) return
      const box = view === 'away' ? null : (stage.anchor?.getBoundingClientRect() ?? null)
      const p = placement(box, width, height)
      const unit = (2 * DISTANCE * Math.tan((FOV * Math.PI) / 360)) / height
      const target = {
        x: (p.cx - width / 2) * unit,
        y: (height / 2 - p.cy) * unit,
        s: (p.radius * unit) / CORE_EXTENT,
      }
      const g = engine.group
      const rate = placed && !reducedMotion ? 4.2 : Infinity
      const ease = (from: number, to: number) => (rate === Infinity ? to : approach(from, to, rate, dt))
      g.position.set(ease(g.position.x, target.x), ease(g.position.y, target.y), 0)
      g.scale.setScalar(ease(g.scale.x, target.s * stage.grip.scale))
      engine.turn.roll = ease(engine.turn.roll, stage.grip.turn)
      placed = true

      const { drag } = stage
      if (drag.dx || drag.dy) {
        const [vx, vy] = [drag.dy * 0.006, drag.dx * 0.006]
        engine.turn.x += vx
        engine.turn.y += vy
        // Keep a little speed, so letting go feels like releasing a heavy object.
        if (dt > 0) Object.assign(engine.turn, { vx: (vx / dt) * 0.5, vy: (vy / dt) * 0.5 })
        drag.dx = drag.dy = 0
      } else if (drag.held) {
        engine.turn.vx = engine.turn.vy = 0
      }

      const assistant = useAssistant.getState()
      const state = selectShown(assistant)
      engine.update(
        dt,
        {
          state,
          progress: assistant.preview === 'executing' ? previewProgress(now) : assistant.progress,
          // Text moves the core as sound does, by its real speed.
          levels: state === 'answering' ? flow.read(now) : levels.read(),
          reducedMotion,
          fast: view !== 'away' && !reducedMotion,
          pointer: stage.head ?? stage.pointer,
          radius: (g.scale.x * CORE_EXTENT) / unit,
        },
        camera as PerspectiveCamera,
        gl.domElement.height,
      )
      advance(now / 1000)

      frames++
      if (now - countedFrom >= 1000) {
        if (countedFrom) report({ fps: Math.round((frames * 1000) / (now - countedFrom)) })
        frames = 0
        countedFrom = now
      }
      // Judge speed only where frames are not deliberately limited.
      if (view === 'home' && !reducedMotion && !document.hidden && elapsed < 1000) {
        samples.push(elapsed)
        if (samples.length >= WINDOW) {
          const next = adaptTier(tier, samples)
          samples = []
          if (next !== tier) onSlow(next)
        }
      } else samples = []
    }
    id = requestAnimationFrame(frame)

    const canvas = gl.domElement
    const lost = () => report({ webglFailed: true })
    const restored = () => report({ webglFailed: false })
    canvas.addEventListener('webglcontextlost', lost)
    canvas.addEventListener('webglcontextrestored', restored)
    return () => {
      cancelAnimationFrame(id)
      canvas.removeEventListener('webglcontextlost', lost)
      canvas.removeEventListener('webglcontextrestored', restored)
      scene.remove(engine.background, engine.group)
      engine.dispose()
    }
  }, [advance, camera, engine, gl, scene, tier])

  return null
}

/** A preview has no real task behind it, so its progress simply runs and repeats. */
const previewProgress = (now: number) => Math.min(1, (now % 9000) / 7600)

export default function CoreCanvas(props: Props) {
  const settings = TIER_SETTINGS[props.tier]
  return (
    <Canvas
      // A new tier needs a new drawing context.
      key={props.tier}
      frameloop="never"
      dpr={[1, settings.dpr]}
      gl={{ antialias: !settings.bloom, alpha: false, toneMapping: ACESFilmicToneMapping }}
      camera={{ fov: FOV, position: [0, 0, DISTANCE], near: 0.5, far: 40 }}
    >
      <Driver {...props} />
      {settings.bloom && (
        <EffectComposer multisampling={settings.samples} enableNormalPass={false}>
          <Bloom mipmapBlur intensity={0.62} luminanceThreshold={0.42} luminanceSmoothing={0.4} radius={0.72} />
          <ToneMapping mode={ToneMappingMode.ACES_FILMIC} />
        </EffectComposer>
      )}
    </Canvas>
  )
}
