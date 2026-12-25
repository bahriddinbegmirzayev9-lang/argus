import { create } from 'zustand'
import type { Tier } from '../core3d/quality'

/** Measured values from the renderer. Null means not measured, never zero. */
interface Telemetry {
  gpu: string | null
  tier: Tier | null
  fps: number | null
  /** True when the browser could not provide WebGL. */
  webglFailed: boolean
  report: (values: Partial<Omit<Telemetry, 'report'>>) => void
}

export const useTelemetry = create<Telemetry>()((set) => ({
  gpu: null,
  tier: null,
  fps: null,
  webglFailed: false,
  report: (values) => set(values),
}))
