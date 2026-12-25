/** Whether this browser can take a picture of the screen. On phones it cannot. */
export const canTakeScreen = (): boolean =>
  typeof (navigator.mediaDevices as MediaDevices | undefined)?.getDisplayMedia === 'function'

/** The browser answers this way when the user closes its question. */
const isRefusal = (error: unknown) => error instanceof DOMException && ['NotAllowedError', 'AbortError'].includes(error.name)

/**
 * One picture of a screen, a window or a page. The browser asks the user which one, and nothing is watched
 * afterwards. Null if they have changed their mind.
 */
export async function takeScreen(name: string): Promise<File | null> {
  let stream: MediaStream
  try {
    stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false })
  } catch (error) {
    if (isRefusal(error)) return null
    throw error
  }
  try {
    const video = document.createElement('video')
    video.muted = true
    video.srcObject = stream
    await video.play()
    const canvas = document.createElement('canvas')
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    canvas.getContext('2d')!.drawImage(video, 0, 0)
    const picture = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/png'))
    if (!picture) throw new Error('the picture is empty')
    return new File([picture], `${name}.png`, { type: 'image/png' })
  } finally {
    for (const track of stream.getTracks()) track.stop()
  }
}
