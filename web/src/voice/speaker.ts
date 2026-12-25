import { api, codeOf, type ErrorCode } from '../api/client'
import { levels } from '../audio/levels'
import { showMicrophone } from '../audio/microphone'
import { useAssistant } from '../state/assistant'
import { useSettings, type Language } from '../state/settings'
import { useSaying, voices } from '../state/voice'

/** Says sentences one after another. While one is heard, the next ones are being made. */

const AHEAD = 2
/** The last thing it said can still be in the room, and in the microphone. (ms) */
const FADES = 350
/** How much quieter it becomes while it finds out whether somebody else speaks. */
const LOWERED = 0.2
/** An open way to the loudspeakers costs work, even if nothing is heard. (ms) */
const RESTS = 8000

interface Output {
  context: AudioContext
  gain: GainNode
  analyser: AnalyserNode
}

let output: Output | null = null
let resting = 0
let current: Speech | null = null
let lowered = false
let held = false
let soundedUntil = 0
/** What was said last, to know it again if the microphone hears it. */
let said: string[] = []

const loudnessNow = () => useSettings.getState().voiceVolume * (lowered ? LOWERED : 1)

function open(): Output {
  window.clearTimeout(resting)
  if (output) return output
  const context = new AudioContext()
  const gain = context.createGain()
  const analyser = context.createAnalyser()
  analyser.fftSize = 1024
  analyser.minDecibels = -88
  analyser.maxDecibels = -22
  analyser.smoothingTimeConstant = 0.6
  gain.gain.value = loudnessNow()
  // The core follows the voice also when it is turned down.
  gain.connect(context.destination)
  output = { context, gain, analyser }
  return output
}

function rest() {
  window.clearTimeout(resting)
  resting = window.setTimeout(() => {
    void output?.context.close()
    output = null
  }, RESTS)
}

const setLoudness = () => output?.gain.gain.setTargetAtTime(loudnessNow(), output.context.currentTime, 0.04)
useSettings.subscribe((now, before) => {
  if (now.voiceVolume !== before.voiceVolume) setLoudness()
})

/** The voice that the user has chosen for a language, or the best one there is. */
export function voiceFor(language: Language): string | null {
  const there = voices.use.getState().value?.voices.filter((voice) => voice.language === language && voice.installed) ?? []
  const wanted = useSettings.getState().voices[language]
  return (there.find((voice) => voice.id === wanted) ?? there.find((voice) => voice.natural) ?? there[0])?.id ?? null
}

/** A natural voice takes a moment to get ready. So that is done while the user still speaks. */
export function wakeVoice() {
  const { voiceSpeed, language } = useSettings.getState()
  const voice = voiceFor(language)
  if (voice?.startsWith('natural/')) void api.say({ text: '', voice, speed: voiceSpeed }).catch(() => undefined)
}

function begin(speech: Speech) {
  stopSpeaking()
  current = speech
  held = lowered = false
  useSaying.setState({ about: speech.about })
}

export class Speech {
  private texts: string[] = []
  private made: { text: string; sound: Promise<AudioBuffer> }[] = []
  private source: AudioBufferSourceNode | null = null
  private busy = false
  private whole = false
  private over = false
  private asking = new AbortController()

  /** `done` is called once, unless it was stopped: with what went wrong, or null. */
  constructor(
    readonly about: string,
    private language: Language,
    private done: (trouble: ErrorCode | null) => void = () => undefined,
  ) {
    begin(this)
  }

  speak(language: Language) {
    this.language = language
  }

  add(sentences: readonly string[]) {
    if (this.over) return
    this.texts.push(...sentences)
    this.prepare()
    void this.go()
  }

  get sounds() {
    return this.source !== null
  }

  /** Nothing will be added any more. */
  finish() {
    this.whole = true
    this.settle()
  }

  stop() {
    if (this.over) return
    this.over = true
    this.asking.abort()
    if (this.source) {
      this.source.stop()
      this.source = null
      soundedUntil = performance.now() + FADES
    }
    if (current === this) current = null
    useSaying.setState({ about: null })
    this.show()
    rest()
  }

  private prepare() {
    const voice = voiceFor(this.language)
    while (this.made.length < AHEAD && this.texts.length > 0) {
      const text = this.texts.shift()!
      const sound = this.make(text, voice)
      // It is looked at when its turn comes. Until then, nobody misses it.
      sound.catch(() => undefined)
      this.made.push({ text, sound })
    }
  }

  private async make(text: string, voice: string | null): Promise<AudioBuffer> {
    const known = voice ?? (await voices.load().then(() => voiceFor(this.language)))
    const sound = await api.say({ text, voice: known ?? 'none', speed: useSettings.getState().voiceSpeed }, this.asking.signal)
    return open().context.decodeAudioData(sound)
  }

  private async go() {
    if (this.busy) return
    this.busy = true
    for (let next = this.made.shift(); next && !this.over; next = this.made.shift()) {
      this.prepare()
      try {
        await this.play(next.text, await next.sound)
      } catch (error) {
        if (this.over) return
        this.stop()
        this.done(codeOf(error))
        return
      }
    }
    this.busy = false
    this.settle()
  }

  private async play(text: string, sound: AudioBuffer) {
    if (this.over) return
    const { context, gain, analyser } = open()
    if (!held) await context.resume()
    if (this.over) return
    said = [...said.slice(-3), text]
    const source = context.createBufferSource()
    source.buffer = sound
    source.connect(gain)
    source.connect(analyser)
    levels.attach(analyser)
    setLoudness()
    useAssistant.getState().dispatch({ type: 'SPEAK' })
    this.source = source
    await new Promise<void>((resolve) => {
      source.onended = () => resolve()
      source.start()
    })
    this.source = null
    soundedUntil = performance.now() + FADES
  }

  /** Between two sentences that are still being written, the assistant is shown as it is: writing. */
  private settle() {
    if (this.busy || this.over || this.made.length > 0) return
    if (!this.whole) return this.show()
    this.stop()
    this.done(null)
  }

  private show() {
    if (output) levels.detach(output.analyser)
    showMicrophone()
    if (useAssistant.getState().state === 'speaking') useAssistant.getState().dispatch({ type: 'FINISH' })
  }
}

export const stopSpeaking = () => current?.stop()

/** Whether something of it can be heard in the room now. */
export const isSounding = () => (current !== null && current.sounds && !held) || performance.now() < soundedUntil

/** Quieter, while it is not clear yet whether somebody interrupts. */
export function lower(on: boolean) {
  if (lowered === on) return
  lowered = on
  setLoudness()
}

/** Silent, but ready to go on at the same place. */
export function hold(on: boolean) {
  if (held === on || !output || !current) return
  held = on
  if (on) soundedUntil = performance.now() + FADES
  void (on ? output.context.suspend() : output.context.resume())
}

export const saidLately = (): readonly string[] => said
