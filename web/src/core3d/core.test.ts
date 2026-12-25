import { PerspectiveCamera } from 'three'
import { BIN_COUNT } from '../audio/levels'
import { ASSISTANT_STATES } from '../state/assistant'
import { BEHAVIOURS, calm } from './behaviours'
import { approach, CoreEngine } from './engine'
import { adaptTier, initialTier, TIER_SETTINGS, WINDOW } from './quality'

describe('behaviours', () => {
  it('gives every state its own look', () => {
    const looks = ASSISTANT_STATES.map((s) => JSON.stringify(BEHAVIOURS[s]))
    expect(new Set(looks).size).toBe(ASSISTANT_STATES.length)
  })

  it('stops ambient movement but keeps meaning with reduced motion', () => {
    for (const s of ASSISTANT_STATES) {
      const c = calm(BEHAVIOURS[s])
      expect([c.latticeSpin, c.ringSpin, c.stream, c.orbit, c.pulse]).toEqual([0, 0, 0, 0, 0])
      expect(c.light).toBe(BEHAVIOURS[s].light)
      expect(c.progress).toBe(BEHAVIOURS[s].progress)
    }
  })
})

describe('engine', () => {
  const frame = (state: (typeof ASSISTANT_STATES)[number]) => ({
    state,
    progress: 0.5,
    levels: { level: 0.6, peak: 0.5, bins: new Float32Array(BIN_COUNT).fill(0.4) },
    reducedMotion: false,
    fast: true,
    pointer: { x: 0.2, y: -0.1 },
    radius: 300,
  })

  it('runs through every state without producing invalid numbers', () => {
    const engine = new CoreEngine(TIER_SETTINGS.low)
    const camera = new PerspectiveCamera(26, 16 / 9)
    camera.position.set(0, 0, 11)
    for (const state of ASSISTANT_STATES)
      for (let i = 0; i < 120; i++) engine.update(1 / 60, frame(state), camera, 1080)
    engine.group.traverse((o) => {
      expect(o.matrixWorld.elements.every(Number.isFinite)).toBe(true)
    })
    engine.dispose()
  })

  it('eases at the same speed whatever the frame rate', () => {
    const oneStep = approach(0, 1, 4, 0.1)
    let many = 0
    for (let i = 0; i < 10; i++) many = approach(many, 1, 4, 0.01)
    expect(many).toBeCloseTo(oneStep, 10)
  })
})

describe('quality', () => {
  it('starts from the graphics card name', () => {
    expect(initialTier('ANGLE (AMD, AMD Radeon Graphics (radeonsi, renoir), OpenGL 4.6)')).toBe('medium')
    expect(initialTier('ANGLE (NVIDIA Corporation, NVIDIA GeForce GTX 1650/PCIe/SSE2)')).toBe('high')
    expect(initialTier('Google SwiftShader')).toBe('low')
    expect(initialTier(null)).toBe('medium')
  })

  it('steps down only when most frames are slow', () => {
    const steady = Array<number>(WINDOW).fill(14)
    const hiccup = [...Array<number>(WINDOW - 10).fill(14), ...Array<number>(10).fill(120)]
    const slow = Array<number>(WINDOW).fill(34)
    expect(adaptTier('high', steady)).toBe('high')
    expect(adaptTier('high', hiccup)).toBe('high')
    expect(adaptTier('high', slow)).toBe('medium')
    expect(adaptTier('medium', slow)).toBe('low')
    expect(adaptTier('low', slow)).toBe('low')
    expect(adaptTier('high', slow.slice(0, 20))).toBe('high')
  })
})
