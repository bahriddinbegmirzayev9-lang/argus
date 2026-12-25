/**
 * One shared reading of live audio, polled once per frame by the core and the
 * meters. It is deliberately not React state: it changes about 60 times a second.
 */
export const BIN_COUNT = 32

export interface Levels {
  /** Loudness, 0 to 1. */
  level: number
  /** Loudest raw sample, 0 to 1. At 1 the input is clipping. */
  peak: number
  /** Spectrum on a logarithmic frequency scale, 0 to 1 each. */
  bins: Float32Array
}

const FLOOR_DB = -58
const CEILING_DB = -12

/** Converts RMS amplitude to a 0 to 1 loudness on a decibel scale. */
export function rmsToLevel(rms: number): number {
  if (!(rms > 0)) return 0
  const db = 20 * Math.log10(rms)
  return Math.min(1, Math.max(0, (db - FLOOR_DB) / (CEILING_DB - FLOOR_DB)))
}

/** Bin edges spaced evenly by pitch, from 80 Hz to 8 kHz. */
export function logBinEdges(sampleRate: number, fftSize: number, count = BIN_COUNT): number[] {
  const low = 80
  const high = Math.min(8000, sampleRate / 2)
  const perBin = sampleRate / fftSize
  return Array.from({ length: count + 1 }, (_, i) =>
    Math.round((low * Math.pow(high / low, i / count)) / perBin),
  )
}

const silent = (): Levels => ({ level: 0, peak: 0, bins: new Float32Array(BIN_COUNT) })

class LevelMeter {
  private analyser: AnalyserNode | null = null
  private time = new Float32Array(0)
  private freq = new Uint8Array(0)
  private edges: number[] = []
  private current = silent()

  attach(analyser: AnalyserNode) {
    this.analyser = analyser
    this.time = new Float32Array(analyser.fftSize)
    this.freq = new Uint8Array(analyser.frequencyBinCount)
    this.edges = logBinEdges(analyser.context.sampleRate, analyser.fftSize)
  }

  detach(analyser: AnalyserNode) {
    // A newer source may already have taken over.
    if (this.analyser !== analyser) return
    this.analyser = null
    this.current = silent()
  }

  read(): Levels {
    const a = this.analyser
    if (!a) return this.current
    a.getFloatTimeDomainData(this.time)
    let sum = 0
    let peak = 0
    for (const v of this.time) {
      sum += v * v
      const abs = Math.abs(v)
      if (abs > peak) peak = abs
    }
    a.getByteFrequencyData(this.freq)
    for (let i = 0; i < BIN_COUNT; i++) {
      const start = this.edges[i] ?? 0
      const end = Math.max(start + 1, this.edges[i + 1] ?? start + 1)
      let max = 0
      for (let k = start; k < end; k++) max = Math.max(max, this.freq[k] ?? 0)
      this.current.bins[i] = max / 255
    }
    this.current.level = rmsToLevel(Math.sqrt(sum / this.time.length))
    this.current.peak = Math.min(1, peak)
    return this.current
  }
}

export const levels = new LevelMeter()
