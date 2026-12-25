import { useAssistant } from '../state/assistant'
import { levels } from './levels'

/**
 * A short synthesised phrase that checks the speakers and drives the core from
 * real output amplitude, the same path speech will use later.
 */
let stopCurrent: (() => void) | null = null

/** Two formant frequencies per syllable, roughly the vowels a, o, i, a. */
const SYLLABLES = [
  { at: 0, pitch: 132, f1: 730, f2: 1090 },
  { at: 0.3, pitch: 148, f1: 570, f2: 840 },
  { at: 0.58, pitch: 165, f1: 300, f2: 2200 },
  { at: 0.95, pitch: 124, f1: 730, f2: 1090 },
] as const
const SYLLABLE_LENGTH = 0.26
const DURATION = 1.7

export async function playTestSound(): Promise<void> {
  stopTestSound()
  const { dispatch } = useAssistant.getState()
  if (!dispatch({ type: 'SPEAK', detail: 'sound_test' })) return
  try {
    const context = new AudioContext()
    const analyser = context.createAnalyser()
    analyser.fftSize = 1024
    analyser.minDecibels = -88
    analyser.maxDecibels = -22
    analyser.smoothingTimeConstant = 0.6
    analyser.connect(context.destination)
    levels.attach(analyser)
    const stop = () => {
      if (stopCurrent !== stop) return
      stopCurrent = null
      levels.detach(analyser)
      void context.close()
    }
    stopCurrent = stop
    await context.resume()

    const start = context.currentTime + 0.05
    for (const s of SYLLABLES) {
      const from = start + s.at
      const voice = context.createOscillator()
      voice.type = 'sawtooth'
      voice.frequency.setValueAtTime(s.pitch * 1.06, from)
      voice.frequency.exponentialRampToValueAtTime(s.pitch * 0.94, from + SYLLABLE_LENGTH)
      const envelope = context.createGain()
      envelope.gain.setValueAtTime(0, from)
      // The narrow filters remove most of the energy, so this peaks near 0.45.
      envelope.gain.linearRampToValueAtTime(2, from + 0.05)
      envelope.gain.exponentialRampToValueAtTime(0.001, from + SYLLABLE_LENGTH)
      for (const [frequency, amount] of [
        [s.f1, 0.8],
        [s.f2, 0.35],
      ] as const) {
        const formant = context.createBiquadFilter()
        formant.type = 'bandpass'
        formant.frequency.value = frequency
        formant.Q.value = 7
        const mix = context.createGain()
        mix.gain.value = amount
        voice.connect(formant).connect(mix).connect(envelope)
      }
      envelope.connect(analyser)
      voice.start(from)
      voice.stop(from + SYLLABLE_LENGTH + 0.02)
    }
    window.setTimeout(() => {
      if (stopCurrent !== stop) return
      stop()
      useAssistant.getState().dispatch({ type: 'FINISH' })
    }, DURATION * 1000)
  } catch {
    stopTestSound()
    useAssistant.getState().dispatch({ type: 'FAIL', detail: 'sound_failed' })
  }
}

export function stopTestSound() {
  stopCurrent?.()
}
