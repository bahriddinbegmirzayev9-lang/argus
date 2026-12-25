import type { Levels } from '../audio/levels'
import { BIN_COUNT } from '../audio/levels'

/** Text fades from the meter with this time constant. */
const FADE_MS = 320
/** This many characters at once raise the level to about two thirds. */
const FULL = 60

/** How fast text arrives, in the form of a sound level, so the core can move with it. */
export class FlowMeter {
  private energy = 0
  private at = 0
  private readonly out: Levels = { level: 0, peak: 0, bins: new Float32Array(BIN_COUNT) }

  add(characters: number, now = performance.now()) {
    this.fade(now)
    this.energy += characters / FULL
  }

  read(now = performance.now()): Levels {
    this.fade(now)
    this.out.level = 1 - Math.exp(-this.energy)
    return this.out
  }

  private fade(now: number) {
    this.energy *= Math.exp(-Math.max(0, now - this.at) / FADE_MS)
    this.at = now
  }
}

export const flow = new FlowMeter()
