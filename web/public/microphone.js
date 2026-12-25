/**
 * Runs beside the page, in the thread of the sound: makes 16,000 samples a second out of what the microphone gives,
 * and hands them over in pieces of 20 ms. The higher tones have to be taken away before.
 *
 * It stands here and not among the other sources, because it is loaded by its address.
 */
const RATE = 16_000
const PIECE = 320

class Microphone extends AudioWorkletProcessor {
  constructor() {
    super()
    this.piece = new Int16Array(PIECE)
    this.filled = 0
    /** Where the next sample lies, counted from the start of the block that comes next. */
    this.at = 0
    this.last = 0
  }

  process([input]) {
    const sound = input?.[0]
    if (!sound) return true
    const step = sampleRate / RATE
    while (this.at < sound.length) {
      const left = Math.floor(this.at)
      const before = left === 0 ? this.last : sound[left - 1]
      const value = before + (sound[left] - before) * (this.at - left)
      this.piece[this.filled++] = Math.max(-32768, Math.min(32767, Math.round(value * 32768)))
      if (this.filled === PIECE) {
        this.port.postMessage(this.piece.buffer, [this.piece.buffer])
        this.piece = new Int16Array(PIECE)
        this.filled = 0
      }
      this.at += step
    }
    this.at -= sound.length
    this.last = sound[sound.length - 1]
    return true
  }
}

registerProcessor('microphone', Microphone)
