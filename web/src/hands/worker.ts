/**
 * Finds hands, or faces, in pictures, away from the page, so that the page stays smooth. Each of these workers looks for
 * one of the two. Pictures come from the page, are looked at once and forgotten. Nothing in here can reach any other
 * computer: see `fetch` below.
 */
import { FaceLandmarker, HandLandmarker, type FaceLandmarkerResult, type HandLandmarkerResult } from '@mediapipe/tasks-vision'
import loader from '@mediapipe/tasks-vision/vision_wasm_module_internal.js?url'
import binary from '@mediapipe/tasks-vision/vision_wasm_module_internal.wasm?url'
import { faceFrom, type SeenFace } from '../face/look'
import type { SeenHand } from './shape'

export type Part = 'hands' | 'face'

export type ToWorker =
  /** `most` of them are looked for. With fewer than that in the picture, each picture is searched for another one. */
  | { kind: 'begin'; part: Part; most: number; model: ArrayBuffer; confidence: number }
  | { kind: 'look'; picture: ImageBitmap; at: number }

export type FromWorker =
  | { kind: 'ready' }
  | { kind: 'failed'; why: string }
  /** Only what this worker looks for can be there. */
  | { kind: 'seen'; at: number; aspect: number; hands: SeenHand[]; faces: SeenFace[] }

const scope = self as unknown as {
  postMessage: (message: FromWorker) => void
  onmessage: ((event: MessageEvent<ToWorker>) => void) | null
  fetch: typeof fetch
}

// The library wants to tell its maker how it is used. The server's rules for pages forbid that as well.
const fetchHere = scope.fetch.bind(self)
scope.fetch = (what, how) => {
  const { origin } = new URL(what instanceof Request ? what.url : what, self.location.href)
  return origin === self.location.origin ? fetchHere(what, how) : Promise.reject(new TypeError('Nothing leaves this computer.'))
}

function handsOf({ landmarks, worldLandmarks, handedness }: HandLandmarkerResult): SeenHand[] {
  return landmarks.map((points, i) => {
    const kind = handedness[i]?.[0]
    return {
      // It names them as in a mirror, and the picture is none.
      side: kind?.categoryName === 'Left' ? 'right' : 'left',
      score: kind?.score ?? 0,
      points: points.map(({ x, y, z }) => ({ x, y, z })),
      body: worldLandmarks[i]!.map(({ x, y, z }) => ({ x, y, z })),
    }
  })
}

/** Only what is needed leaves here: where a face looks, and not its points. */
function facesOf({ faceLandmarks, facialTransformationMatrixes }: FaceLandmarkerResult, aspect: number): SeenFace[] {
  return faceLandmarks.flatMap((points, i) => {
    const matrix = facialTransformationMatrixes[i]?.data
    return matrix ? [faceFrom(points, matrix, aspect)] : []
  })
}

type Find = (picture: ImageBitmap, at: number) => { hands: SeenHand[]; faces: SeenFace[] }

let find: Find | null = null

async function begin({ part, most, model, confidence }: Extract<ToWorker, { kind: 'begin' }>): Promise<Find> {
  const program = { wasmLoaderPath: loader, wasmBinaryPath: binary }
  // On the processor. The graphics card would be twice as fast, but it draws the interface at the same time, and then
  // it is not.
  const usual = { baseOptions: { modelAssetBuffer: new Uint8Array(model), delegate: 'CPU' }, runningMode: 'VIDEO' } as const
  if (part === 'face') {
    const finder = await FaceLandmarker.createFromOptions(program, { ...usual, numFaces: most, outputFacialTransformationMatrixes: true })
    return (picture, at) => ({ hands: [], faces: facesOf(finder.detectForVideo(picture, at), picture.width / picture.height) })
  }
  const finder = await HandLandmarker.createFromOptions(program, {
    ...usual,
    numHands: most,
    minHandDetectionConfidence: confidence,
    minHandPresenceConfidence: confidence,
    minTrackingConfidence: Math.max(0.3, confidence - 0.1),
  })
  return (picture, at) => ({ hands: handsOf(finder.detectForVideo(picture, at)), faces: [] })
}

scope.onmessage = async ({ data }) => {
  try {
    if (data.kind === 'begin') {
      find = await begin(data)
      scope.postMessage({ kind: 'ready' })
      return
    }
    const { picture, at } = data
    const aspect = picture.width / picture.height
    const seen = find?.(picture, at) ?? { hands: [], faces: [] }
    picture.close()
    scope.postMessage({ kind: 'seen', at, aspect, ...seen })
  } catch (error) {
    scope.postMessage({ kind: 'failed', why: String(error) })
  }
}
