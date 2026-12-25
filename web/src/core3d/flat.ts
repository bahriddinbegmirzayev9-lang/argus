import { useSettings } from '../state/settings'
import { useTelemetry } from '../state/telemetry'
import { isSoftware } from './gpu'

/**
 * Whether the core is drawn flat: there is no WebGL, it has stopped, or the processor would have to stand in for a
 * graphics card. That last one is slow and heats the computer, so it only happens if the user picks a quality.
 */
export function useFlat(): boolean {
  const failed = useTelemetry((s) => s.webglFailed)
  const software = useTelemetry((s) => isSoftware(s.gpu))
  const automatic = useSettings((s) => s.quality === 'auto')
  return failed || (software && automatic)
}
