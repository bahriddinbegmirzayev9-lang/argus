import { api, ApiError } from '../api/client'
import { createNotice, forgetFaces } from '../face/notice'
import { faceModel } from '../state/face'
import { handModel, movesRealMouse, useHands, useHandSettings, type HandTrouble } from '../state/hands'
import { createReader, type Reading } from './reader'
import type { SeenHand } from './shape'
import type { FromWorker, Part, ToWorker } from './worker'

/**
 * The camera, and what is seen with it. Pictures go from the camera to a worker of this page and are forgotten there.
 * None is stored, and none leaves the browser: not to the server, and not to a model.
 */

export interface Seen {
  reading: Reading
  hands: readonly SeenHand[]
  /** Width of the picture for a height of 1. */
  aspect: number
}

type Listener = (seen: Seen | null) => void

interface Session {
  stream: MediaStream
  video: HTMLVideoElement
  workers: readonly Worker[]
  /** Looks at the picture that the camera has now. */
  look: () => void
  /** Says when to look while nobody sees the page. */
  clock: Worker | null
}

type SeenMessage = Extract<FromWorker, { kind: 'seen' }>

/** A worker, and what is done with what it sees. */
interface Eye {
  worker: Worker
  /** The time between two pictures, at least. (ms) Null while it needs none. */
  gap: () => number | null
  seen: (what: SeenMessage) => void
  broken: () => void
}

let session: Session | null = null
/** Raised on every start and stop, so that a late answer of the browser can be ignored. */
let attempt = 0
/** It was turned off because nobody sees the page. */
let paused = false
const listeners = new Set<Listener>()
/** The interface shows numbers this often. */
const TELL_MS = 250
const STARTING_MS = 30_000
/** Without any hand for some time, fewer pictures are enough to notice the next one. */
const REST_AFTER_MS = 3000
const REST_MS = 100
/** So often it is looked whether there is a second hand, and so long both are followed once there was. */
const SECOND_MS = 200
const BOTH_MS = 400
/** A head moves slowly. */
const FACE_MS = 70
/** The user, and somebody beside them. */
const FACES = 2

/** Hears what is seen in every picture, and null when the camera is off. */
export function onHands(listener: Listener): () => void {
  listeners.add(listener)
  return () => void listeners.delete(listener)
}

const tell = (seen: Seen | null) => listeners.forEach((listener) => listener(seen))

class Trouble extends Error {
  readonly code: HandTrouble
  constructor(code: HandTrouble) {
    super(code)
    this.code = code
  }
}

export function describeCameraError(error: unknown): HandTrouble {
  if (error instanceof Trouble) return error.code
  const name = error instanceof Error || error instanceof DOMException ? error.name : ''
  if (name === 'NotAllowedError' || name === 'SecurityError') return 'camera_denied'
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'camera_missing'
  if (name === 'NotReadableError' || name === 'AbortError') return 'camera_busy'
  return 'hands_failed'
}

async function openCamera(): Promise<MediaStream> {
  const media = navigator.mediaDevices as MediaDevices | undefined
  if (!media || typeof Worker === 'undefined' || typeof createImageBitmap === 'undefined') throw new Trouble('camera_unsupported')
  const { deviceId } = useHandSettings.getState()
  return media.getUserMedia({
    // More detail would only make it slower: the model looks at a picture of 224 by 224 points.
    video: { width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 30 }, ...(deviceId ? { deviceId: { ideal: deviceId } } : {}) },
    audio: false,
  })
}

/** The worker is noted in `all` at once, so that it can be ended while it is still starting. */
function openWorker(part: Part, most: number, model: ArrayBuffer, all: Worker[]): Promise<Worker> {
  const worker = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' })
  all.push(worker)
  return new Promise((resolve, reject) => {
    const failed = () => {
      worker.terminate()
      reject(new Trouble('hands_failed'))
    }
    const timer = window.setTimeout(failed, STARTING_MS)
    worker.onerror = failed
    worker.onmessage = ({ data }: MessageEvent<FromWorker>) => {
      window.clearTimeout(timer)
      if (data.kind === 'ready') resolve(worker)
      else failed()
    }
    const begin: ToWorker = { kind: 'begin', part, most, model, confidence: useHandSettings.getState().confidence }
    worker.postMessage(begin, [model])
  })
}

/**
 * Shows a worker one picture after another. The next one only goes out once the last was understood, so nothing piles
 * up; and then at once, if the camera has a newer one by then. The result is to be called for every picture there is.
 */
function show({ worker, gap, seen, broken }: Eye, video: HTMLVideoElement, mine: number): () => void {
  let busy = false
  let missed = false
  let last = -Infinity
  const look = async () => {
    if (mine !== attempt || video.readyState < 2) return
    missed = busy
    const at = performance.now()
    const wait = gap()
    if (busy || wait === null || at - last < wait) return
    busy = true
    last = at
    try {
      const picture = await createImageBitmap(video)
      const ask: ToWorker = { kind: 'look', picture, at }
      if (mine === attempt) worker.postMessage(ask, [picture])
      else picture.close()
    } catch {
      // The camera changes its size, or has just been turned off.
      busy = false
    }
  }
  worker.onerror = broken
  worker.onmessage = ({ data }: MessageEvent<FromWorker>) => {
    if (mine !== attempt) return
    busy = false
    if (data.kind !== 'seen') return broken()
    seen(data)
    if (missed) void look()
  }
  return () => void look()
}

/** What is done with the hands in every picture. */
function createListener() {
  const reader = createReader(() => useHandSettings.getState())
  let last = -Infinity
  let told = 0
  let count = 0
  let delays = 0
  return ({ hands, at, aspect }: SeenMessage) => {
    // Two workers take turns, and one of them may still have been busy with an older picture.
    if (at <= last) return
    last = at
    const now = performance.now()
    const reading = reader.read(hands, at, aspect)
    tell({ reading, hands, aspect })
    count++
    delays += now - at
    const sign = reading.signs.find((one) => one.kind === 'gesture')
    if (sign) useHands.setState({ done: { gesture: sign.gesture, at: Date.now() } })
    if (now - told < TELL_MS) return
    const speed = told ? { pictures: Math.round((count * 1000) / (now - told)), delay: Math.round(delays / count) } : null
    useHands.setState({ hands: reading.hands, held: reading.held?.gesture ?? null, speed })
    told = now
    count = delays = 0
  }
}

/**
 * Nearly always there is one hand, and looking for one only takes half of the time. So that is what the first worker
 * does. The second one looks now and then whether there are two, and takes over as long as there are.
 */
function handEyes(one: Worker, two: Worker): Eye[] {
  const read = createListener()
  const broken = () => fail('hands_failed')
  let anyAt = performance.now()
  let bothAt = -Infinity
  const both = () => performance.now() - bothAt < BOTH_MS
  const noted = (what: SeenMessage) => {
    if (what.hands.length > 0) anyAt = performance.now()
    return what
  }
  return [
    {
      worker: one,
      gap: () => (both() ? null : performance.now() - anyAt > REST_AFTER_MS ? REST_MS : 0),
      broken,
      seen: (what) => {
        if (!both()) read(noted(what))
      },
    },
    {
      worker: two,
      gap: () => (both() ? 0 : performance.now() - anyAt < BOTH_MS ? SECOND_MS : null),
      broken,
      seen: (what) => {
        if (what.hands.length > 1) bothAt = performance.now()
        if (both()) read(noted(what))
      },
    },
  ]
}

/** Without the face, hands are still followed. */
function faceEye(worker: Worker): Eye {
  const notice = createNotice()
  const broken = () => {
    worker.terminate()
    forgetFaces(true)
  }
  return { worker, gap: () => FACE_MS, broken, seen: ({ faces, at }) => notice(faces, at) }
}

/** Returns what looks at the picture of this moment. */
function watch(video: HTMLVideoElement, eyes: Eye[], mine: number): () => void {
  const looks = eyes.map((eye) => show(eye, video, mine))
  const look = () => looks.forEach((one) => one())
  const next = () => {
    if (mine !== attempt) return
    if ('requestVideoFrameCallback' in video) video.requestVideoFrameCallback(picture)
    else window.setTimeout(picture, 33)
  }
  const picture = () => {
    look()
    next()
  }
  next()
  return look
}

/** Nobody is told about new pictures in a page that is not seen. So a worker keeps time for it. */
function keepTime() {
  if (!session) return
  if (!document.hidden) {
    session.clock?.terminate()
    session.clock = null
  } else if (!session.clock) {
    session.clock = new Worker(new URL('./clock.ts', import.meta.url), { type: 'module' })
    session.clock.onmessage = session.look
  }
}

/** Null if it is not wanted, or not there. Hands are followed without it as well. */
async function faceFile(): Promise<ArrayBuffer | null> {
  if (!useHandSettings.getState().face) return null
  return api.faceModelFile().catch((error: unknown) => {
    if (!(error instanceof ApiError && error.code === 'not_found')) throw error
    void faceModel.load()
    return null
  })
}

export async function startHands(): Promise<boolean> {
  if (useHands.getState().phase !== 'off') return true
  const mine = ++attempt
  paused = false
  useHands.setState({ phase: 'asking', failed: null, done: null })
  let stream: MediaStream | null = null
  const workers: Worker[] = []
  const letGo = () => {
    stream?.getTracks().forEach((track) => track.stop())
    workers.forEach((worker) => worker.terminate())
  }
  const late = () => {
    if (mine === attempt) return false
    // It was turned off while the browser was still asking, or while the model was loading.
    letGo()
    return true
  }
  try {
    // Without the model there is no reason to ask for the camera.
    const model = await api.handModelFile().catch((error: unknown) => {
      if (!(error instanceof ApiError && error.code === 'not_found')) throw error
      void handModel.load()
      throw new Trouble('model_missing')
    })
    if (late()) return false
    const face = await faceFile()
    if (late()) return false
    stream = await openCamera()
    if (late()) return false
    useHands.setState({ phase: 'loading' })
    const [two, one, faces] = await Promise.all([
      openWorker('hands', 2, model.slice(0), workers),
      openWorker('hands', 1, model, workers),
      face && openWorker('face', FACES, face, workers).catch(() => 'broken' as const),
    ])
    if (late()) return false
    const video = document.createElement('video')
    video.muted = true
    video.playsInline = true
    video.srcObject = stream
    await video.play()
    if (late()) return false
    const look = watch(video, [...handEyes(one, two), ...(faces && faces !== 'broken' ? [faceEye(faces)] : [])], mine)
    session = { stream, video, workers, look, clock: null }
    keepTime()
    // Unplugging the camera ends the track without any call from us.
    stream.getVideoTracks()[0]?.addEventListener('ended', () => {
      if (mine === attempt) fail('camera_lost')
    })
    useHands.setState({ phase: 'on' })
    if (faces === 'broken') forgetFaces(true)
    return true
  } catch (error) {
    if (late()) return false
    letGo()
    fail(describeCameraError(error))
    return false
  }
}

function fail(why: HandTrouble) {
  stopHands()
  useHands.setState({ failed: why })
}

/** Turns the camera off at once, or takes back the request for it. */
export function stopHands() {
  attempt++
  paused = false
  session?.stream.getTracks().forEach((track) => track.stop())
  session?.workers.forEach((worker) => worker.terminate())
  session?.clock?.terminate()
  if (session) session.video.srcObject = null
  session = null
  forgetFaces()
  useHands.setState({ phase: 'off', failed: null, hands: 0, held: null, speed: null })
  tell(null)
}

/** Starts again with other settings of the camera. */
export async function restartHands() {
  if (useHands.getState().phase === 'off') return
  stopHands()
  await startHands()
}

/** The picture of the camera, to show it to the user. Null while it is off. */
export const cameraStream = () => session?.stream ?? null

/**
 * Nobody sees the page, so it does not look either, and goes on when the user is back. Unless the hand moves the mouse of
 * the whole computer: then the user is in another program with it, where a sign on the screen says so.
 */
export function watchVisibility(): () => void {
  const changed = () => {
    if (movesRealMouse()) keepTime()
    else if (document.hidden && useHands.getState().phase === 'on') {
      stopHands()
      paused = true
    } else if (!document.hidden && paused) void startHands()
  }
  document.addEventListener('visibilitychange', changed)
  return () => document.removeEventListener('visibilitychange', changed)
}
