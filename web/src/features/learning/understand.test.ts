import { passage, sourceOf } from '../../testing/fakeServer'
import { placeOnWeb } from './places'
import { isYouTube, mediaOf } from './understand'

const file = (name: string, type = '') => ({ file: new File([''], name, { type }) })

describe('what somebody brings', () => {
  it.each([
    'https://www.youtube.com/watch?v=1X1DWAmbOKQ', 'youtube.com/watch?v=1X1DWAmbOKQ&t=5', 'https://youtu.be/1X1DWAmbOKQ', 'm.youtube.com/shorts/abc', 'https://www.youtube.com/live/abc',
  ])('knows the video %s', (address) => {
    expect(isYouTube(address)).toBe(true)
    expect(mediaOf({ address })).toBe('film')
  })

  it.each(['https://www.youtube.com/@channel', 'notyoutube.com/watch?v=1', 'https://example.org/?u=youtube.com/watch?v=1', 'https://vimeo.com/1'])('takes %s for a page', (address) => {
    expect(isYouTube(address)).toBe(false)
    expect(mediaOf({ address })).toBeNull()
  })

  it('knows recordings by their type or their name', () => {
    expect(mediaOf(file('dars', 'audio/mpeg'))).toBe('sound')
    expect(mediaOf(file('Maʼruza 1.M4A'))).toBe('sound')
    expect(mediaOf(file('dars.mkv'))).toBe('film')
    expect(mediaOf(file('dars.webm', 'video/webm'))).toBe('film')
    expect(mediaOf(file('mp3 haqida.txt', 'text/plain'))).toBeNull()
    expect(mediaOf({ name: 'Suv', text: 'video.mp4' })).toBeNull()
  })
})

describe('a moment on the web', () => {
  const at = (address: string) => placeOnWeb(sourceOf('Dars', { kind: 'video', address }), passage(1, '', { start_ms: 65_900 }))

  it('is part of the address', () => {
    expect(at('https://www.youtube.com/watch?v=abc&t=3s')).toBe('https://www.youtube.com/watch?v=abc&t=65s')
    expect(at('https://youtu.be/abc')).toBe('https://youtu.be/abc?t=65s')
    expect(at('https://example.org/podcast.mp3')).toBe('https://example.org/podcast.mp3#t=65')
  })
})
