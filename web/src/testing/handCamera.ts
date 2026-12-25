import { vi } from 'vitest'
import type { SeenFace } from '../face/look'
import type { SeenHand } from '../hands/shape'
import type { FromWorker, Part, ToWorker } from '../hands/worker'
import { ASPECT } from './hand'

/** For tests: a camera without pictures, and a worker that finds the hands that a test wants it to find. */
export function inventCamera() {
  const track = Object.assign(new EventTarget(), { stop: vi.fn(), kind: 'video' })
  const stream = { getTracks: () => [track], getVideoTracks: () => [track] } as unknown as MediaStream
  const getUserMedia = vi.fn<(wanted: MediaStreamConstraints) => Promise<MediaStream>>(() => Promise.resolve(stream))
  const cameras = [{ deviceId: 'two', kind: 'videoinput', label: 'Second camera' }]
  const media = Object.assign(new EventTarget(), { getUserMedia, enumerateDevices: () => Promise.resolve(cameras) })
  Object.defineProperty(navigator, 'mediaDevices', { value: media, configurable: true })

  const workers: InventedWorker[] = []
  /** What cannot be looked for. */
  const broken: Part[] = []
  /** The one that looks for as many of these. */
  const worker = (part: Part, most: number) => workers.findLast(({ begin }) => begin?.part === part && begin.most === most)
  class InventedWorker {
    onmessage: ((event: { data: FromWorker }) => void) | null = null
    onerror: (() => void) | null = null
    asked: ToWorker[] = []
    ended = false
    begin: Extract<ToWorker, { kind: 'begin' }> | null = null
    constructor() {
      workers.push(this)
    }
    postMessage(message: ToWorker) {
      this.asked.push(message)
      if (message.kind !== 'begin') return
      this.begin = message
      queueMicrotask(() => this.say(broken.includes(message.part) ? { kind: 'failed', why: 'a test' } : { kind: 'ready' }))
    }
    say(data: FromWorker) {
      if (!this.ended) this.onmessage?.({ data })
    }
    terminate() {
      this.ended = true
    }
  }
  vi.stubGlobal('Worker', InventedWorker)
  vi.stubGlobal('createImageBitmap', () => Promise.resolve({ width: 640, height: 480, close: () => undefined }))
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()

  let at = 1_000
  /** What is seen for some time, 30 times a second. */
  function show(hands: SeenHand[] | ((part: number) => SeenHand[]), ms = 34, faces: SeenFace[] = []) {
    const pictures = Math.max(1, Math.round(ms / 33))
    for (let n = 1; n <= pictures; n++) {
      at += 33
      const seen = { kind: 'seen', at, aspect: ASPECT, hands: [], faces: [] } as const
      const there = typeof hands === 'function' ? hands(n / pictures) : hands
      worker('hands', 2)!.say({ ...seen, hands: there.slice(0, 2), faces: [] })
      worker('hands', 1)!.say({ ...seen, hands: there.slice(0, 1), faces: [] })
      worker('face', 2)?.say({ ...seen, hands: [], faces })
    }
  }
  return { track, media, getUserMedia, workers, worker, broken, show, stream }
}
