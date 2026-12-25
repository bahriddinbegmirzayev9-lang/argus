import { create } from 'zustand'
import { useSettings } from './settings'

/** Where a recording stands that is open. There is one at most, and it ends with the page that shows it. */
interface Sound {
  ms: number
  playing: boolean
  /** It could not be played. */
  lost: boolean
}

export const useSound = create<Sound>()(() => ({ ms: 0, playing: false, lost: false }))

/** What plays it. A recording of which only the words are kept has none. */
let player: HTMLAudioElement | null = null

/** Begins with another recording. Nothing is loaded before it is played. Returns how to put it away. */
export function openSound(address: string | null): () => void {
  useSound.setState(useSound.getInitialState(), true)
  if (address === null) return () => undefined
  const audio = new Audio()
  const closed = new AbortController()
  const on = (event: string, then: () => void) => audio.addEventListener(event, then, { signal: closed.signal })
  audio.preload = 'none'
  audio.src = address
  audio.defaultPlaybackRate = audio.playbackRate = useSettings.getState().speed
  on('timeupdate', () => {
    // During a jump it still tells the time from before.
    if (!audio.seeking) useSound.setState({ ms: Math.round(audio.currentTime * 1000) })
  })
  on('play', () => useSound.setState({ playing: true }))
  on('pause', () => useSound.setState({ playing: false }))
  on('error', () => useSound.setState({ playing: false, lost: true }))
  player = audio
  return () => {
    closed.abort()
    audio.pause()
    // Otherwise the browser would go on loading it.
    audio.removeAttribute('src')
    audio.load()
    if (player === audio) player = null
  }
}

/** Goes to a moment, whether it is being played or not. */
export function seek(ms: number): void {
  useSound.setState({ ms })
  if (player) player.currentTime = ms / 1000
}

export function play(): void {
  if (!player) return
  if (player.error) {
    player.load()
    player.currentTime = useSound.getState().ms / 1000
  }
  useSound.setState({ lost: false })
  player.play().catch((failure: unknown) => {
    // Pausing before it has begun is no failure.
    if (!(failure instanceof DOMException && failure.name === 'AbortError')) useSound.setState({ playing: false, lost: true })
  })
}

export const pause = () => player?.pause()

/** For this recording and all that follow. */
export function changeSpeed(speed: number): void {
  useSettings.getState().update({ speed })
  if (player) player.defaultPlaybackRate = player.playbackRate = speed
}
