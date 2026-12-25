import { useAssistant, type DetailCode } from '../state/assistant'
import { useSettings } from '../state/settings'
import { levels } from './levels'

/**
 * The microphone. It hands over what it hears in pieces of 20 ms, and shows how loud it is.
 * What becomes of the pieces is decided in `voice/talking.ts`. Nothing is kept here.
 */
interface Session {
  stream: MediaStream
  context: AudioContext
  analyser: AnalyserNode
}

let session: Session | null = null
/** Increases on every start and stop, so a late permission answer can be ignored. */
let attempt = 0

export function describeMicError(error: unknown): DetailCode {
  const name = error instanceof Error || error instanceof DOMException ? error.name : ''
  if (name === 'NotAllowedError' || name === 'SecurityError') return 'mic_denied'
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'mic_missing'
  return 'mic_failed'
}

export const isMicOn = () => session !== null

/** Its helper, which runs beside the page. The address is fixed, because the page may only load its own files. */
const HELPER = '/microphone.js'

export async function startMicrophone(hear: (piece: Int16Array) => void): Promise<boolean> {
  if (session) return true
  const { dispatch } = useAssistant.getState()
  if (!dispatch({ type: 'REQUEST_PERMISSION', detail: 'mic_permission' })) return false
  const mine = ++attempt
  let stream: MediaStream | null = null
  try {
    const deviceId = useSettings.getState().micDeviceId
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        ...(deviceId ? { deviceId: { ideal: deviceId } } : {}),
      },
    })
    if (mine !== attempt) {
      // The user pressed stop while the browser was still asking.
      stream.getTracks().forEach((t) => t.stop())
      return false
    }
    const context = new AudioContext()
    const analyser = context.createAnalyser()
    analyser.fftSize = 1024
    analyser.minDecibels = -88
    analyser.maxDecibels = -22
    analyser.smoothingTimeConstant = 0.72
    const source = context.createMediaStreamSource(stream)
    source.connect(analyser)
    await Promise.all([context.resume(), context.audioWorklet.addModule(HELPER)])
    if (mine !== attempt) {
      stream.getTracks().forEach((t) => t.stop())
      void context.close()
      return false
    }
    const helper = new AudioWorkletNode(context, 'microphone', { numberOfOutputs: 0, channelCount: 1, channelCountMode: 'explicit' })
    helper.port.onmessage = ({ data }: MessageEvent<ArrayBuffer>) => {
      if (session?.stream === stream) hear(new Int16Array(data))
    }
    // Speech is recognised from tones below 8 kHz. Higher ones would come back as noise.
    source.connect(lowPass(context, 0.541)).connect(lowPass(context, 1.307)).connect(helper)
    session = { stream, context, analyser }
    levels.attach(analyser)
    // Unplugging the device ends the track without any call from us.
    stream.getAudioTracks()[0]?.addEventListener('ended', () => {
      if (!session || session.stream !== stream) return
      release()
      useAssistant.getState().dispatch({ type: 'FAIL', detail: 'mic_missing' })
    })
    return dispatch({ type: 'LISTEN', detail: 'mic_on' })
  } catch (error) {
    stream?.getTracks().forEach((t) => t.stop())
    if (mine === attempt) dispatch({ type: 'FAIL', detail: describeMicError(error) })
    return false
  }
}

function lowPass(context: AudioContext, q: number): BiquadFilterNode {
  const filter = context.createBiquadFilter()
  filter.type = 'lowpass'
  filter.frequency.value = 7000
  filter.Q.value = 20 * Math.log10(q)
  return filter
}

/** The core follows the microphone again, after it has followed something else. */
export function showMicrophone() {
  if (session) levels.attach(session.analyser)
}

/** Without sound it stays open, so that it can go on at once. */
export function muteMicrophone(muted: boolean) {
  session?.stream.getAudioTracks().forEach((track) => (track.enabled = !muted))
}

function release() {
  if (!session) return
  levels.detach(session.analyser)
  session.stream.getTracks().forEach((t) => t.stop())
  void session.context.close()
  session = null
}

/** Turns the microphone off at once, or cancels a pending request for it. */
export function stopMicrophone() {
  attempt++
  release()
}
