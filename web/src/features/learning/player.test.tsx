import { act, screen, waitFor, within } from '@testing-library/react'
import type { Note, Passage, Picture, Source } from '../../api/client'
import en from '../../i18n/en'
import { sources } from '../../state/learning'
import { useSettings } from '../../state/settings'
import { useSound } from '../../state/sound'
import { json, note, passage, sourceOf } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'
import { lostParts } from './parts'

/** The test environment plays nothing. This keeps what a page would have played. */
let sound: HTMLMediaElement | null = null
let playing = false
const use = (element: HTMLMediaElement) => {
  sound = element
  playing = true
}

beforeEach(() => {
  forgetEverything()
  sound = null
  playing = false
  vi.spyOn(HTMLMediaElement.prototype, 'load').mockImplementation(() => undefined)
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(function (this: HTMLMediaElement) {
    use(this)
    this.dispatchEvent(new Event('play'))
    return Promise.resolve()
  })
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(function (this: HTMLMediaElement) {
    playing = false
    this.dispatchEvent(new Event('pause'))
  })
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const LESSON = sourceOf('Suv aylanishi.mp4', {
  id: 'lesson', kind: 'video', media_type: 'video/mp4', duration_ms: 100_000, original: false, sound: true, pictures: 2, passages: 3,
})
const PASSAGES = [
  passage(1, 'Assalomu alaykum. Bugun suv haqida gapiramiz. ', { origin: 'heard', start_ms: 0, end_ms: 40_000, times: [[0, 0], [18, 12_000]] }),
  passage(2, '97 % shoʻr suv', { origin: 'seen', start_ms: 30_000, end_ms: 100_000 }),
  passage(3, 'Suv dengizdan bugʻlanadi.', { origin: 'heard', start_ms: 40_000, end_ms: 90_000, times: [[0, 40_000]] }),
]
const picture = (id: string, at_ms: number, passage_id: number | null = null): Picture =>
  ({ id, media_type: 'image/jpeg', width: 1280, height: 720, page: null, at_ms, passage_id })
const PICTURES = [picture('first', 0), picture('second', 30_000, 2)]
const words = en.learning.player

async function openLesson(values: Partial<Source> = {}, { passages = PASSAGES as Passage[], pictures = PICTURES, notes = [] as Note[], search = '' } = {}) {
  const source = { ...LESSON, ...values }
  const app = openApp(`/learning/sources/lesson${search}`, {
    'GET sources': () => json([source]),
    'GET sources/lesson': () => json({ source, passages, pictures }),
    'GET notes': () => json(notes),
  })
  const player = await screen.findByRole('region', { name: source.name })
  return { ...app, player, scale: within(player).getByRole('slider', { name: en.learning.position }) }
}

const button = (name: string, within_: HTMLElement) => within(within_).getByRole('button', { name })
const reader = () => screen.getByRole('region', { name: en.learning.says })
const said = () => reader().querySelector('[data-said]')?.textContent ?? null
/** The sound comes to a moment by itself. */
const comeTo = (seconds: number) =>
  act(() => {
    sound!.currentTime = seconds
    sound!.dispatchEvent(new Event('timeupdate'))
  })
/** Which picture can be seen. */
const still = (box: HTMLElement) => /pictures\/(\w+)/.exec([...box.querySelectorAll('img')].find((one) => !one.hidden)!.src)![1]

describe('listening to a recording', () => {
  it('shows with the sound what is said and seen at that moment', async () => {
    const { user, player, scale } = await openLesson()
    expect(player).toHaveTextContent('0:00 / 1:40')
    expect(said()).toBeNull()
    expect(sound).toBeNull()
    await user.click(button(words.play, player))
    expect(sound!.src).toContain('/api/sources/lesson/sound')
    expect(said()).toBe('Assalomu alaykum. ')
    expect(still(player)).toBe('first')
    comeTo(13)
    expect(said()).toBe('Bugun suv haqida gapiramiz. ')
    expect(player).toHaveTextContent('0:13 / 1:40')
    expect(scale).toHaveAttribute('aria-valuetext', '0:13, 13%')
    comeTo(31)
    // A slide is not something that is said.
    expect(said()).toBe('Bugun suv haqida gapiramiz. ')
    expect(still(player)).toBe('second')
    await user.click(button(words.pause, player))
    expect(playing).toBe(false)
    expect(button(words.play, player)).toBeInTheDocument()
  })

  it('goes on from where the text or the time is clicked', async () => {
    const { user, player } = await openLesson()
    await waitFor(() => expect(reader()).toHaveTextContent('bugʻlanadi'))
    await user.click(within(reader()).getByText('Suv dengizdan bugʻlanadi.'))
    expect(sound!.currentTime).toBe(40)
    expect(playing).toBe(true)
    expect(said()).toBe('Suv dengizdan bugʻlanadi.')
    await user.click(within(reader()).getByTitle(words.from('0:30')))
    expect(sound!.currentTime).toBe(30)
    expect(player).toHaveTextContent('0:30 / 1:40')
  })

  it('can be moved with the keys', async () => {
    const { user, scale, player } = await openLesson()
    act(() => scale.focus())
    await user.keyboard('{ArrowRight}{ArrowRight}')
    expect(player).toHaveTextContent('0:10 / 1:40')
    await user.keyboard('{PageUp}{ArrowLeft}')
    expect(player).toHaveTextContent('0:15 / 1:40')
    expect(said()).toBe('Bugun suv haqida gapiramiz. ')
    await user.keyboard('{End}')
    expect(player).toHaveTextContent('1:40 / 1:40')
    await user.keyboard('{Home}{ArrowLeft}')
    expect(player).toHaveTextContent('0:00 / 1:40')
    expect(playing).toBe(false)
  })

  it('begins at the place that a statement rests on', async () => {
    const rests = note('Suv dengizdan bugʻlanadi.', { id: 'vapour', source_id: 'lesson', passage_id: 3, start_ms: 40_000, quote: 'dengizdan bugʻlanadi' })
    const { user, player } = await openLesson({}, { notes: [rests], search: '?n=vapour' })
    await waitFor(() => expect(player).toHaveTextContent('0:40 / 1:40'))
    // The words are marked within what is being said.
    expect(reader().querySelector('[data-said] mark')).toHaveTextContent('dengizdan bugʻlanadi')
    await user.click(button(words.play, player))
    expect(sound!.currentTime).toBe(40)
  })

  it('shows on its scale how much of it was studied', async () => {
    const { player, server } = await openLesson()
    const strip = () => player.querySelector<HTMLElement>('[role="slider"] > span > span')!.style.backgroundImage
    expect(strip()).not.toContain('--studied')
    server.on('GET sources', () => json([{ ...LESSON, studied: 3 }]))
    await act(() => sources.load())
    expect(strip()).toContain('--studied')
  })

  it('keeps the speed for all recordings', async () => {
    const { user, player } = await openLesson()
    await user.selectOptions(within(player).getByRole('combobox', { name: words.speed }), '1.5×')
    expect(useSettings.getState().speed).toBe(1.5)
    await user.click(button(words.play, player))
    expect(sound!.playbackRate).toBe(1.5)
  })

  it('shows the pictures large, and leafs through them', async () => {
    const { user, player } = await openLesson()
    await user.click(within(player).getByTitle(words.larger))
    const large = await screen.findByRole('dialog', { name: LESSON.name })
    expect(still(large)).toBe('first')
    expect(button(words.previous, large)).toHaveAttribute('aria-disabled', 'true')
    await user.click(button(words.previous, large))
    expect(still(large)).toBe('first')
    await user.click(button(words.next, large))
    expect(still(large)).toBe('second')
    expect(large).toHaveTextContent('0:30 / 1:40')
    await user.keyboard('{ArrowLeft}')
    expect(still(large)).toBe('first')
    await user.click(button(words.play, large))
    comeTo(35)
    expect(still(large)).toBe('second')
  })

  it('stays within reach when the page is scrolled', async () => {
    let tell: (entries: Pick<IntersectionObserverEntry, 'isIntersecting'>[]) => void = () => undefined
    vi.stubGlobal('IntersectionObserver', class {
      constructor(callback: typeof tell) {
        tell = callback
      }
      observe = () => undefined
      disconnect = () => undefined
    })
    const { user, player } = await openLesson()
    act(() => tell([{ isIntersecting: false }]))
    // What was never begun needs no second player.
    expect(within(reader()).queryByRole('button', { name: words.play })).not.toBeInTheDocument()
    await user.click(button(words.play, player))
    comeTo(13)
    expect(button(words.pause, reader()).parentElement).toHaveTextContent('0:13 / 1:40')
    await user.click(button(words.pause, reader()))
    expect(playing).toBe(false)
    act(() => tell([{ isIntersecting: true }]))
    expect(within(reader()).queryByRole('button', { name: words.play })).not.toBeInTheDocument()
  })

  it('says that the sound cannot be played, and ends when the page is left', async () => {
    const { user, player, router } = await openLesson()
    await user.click(button(words.play, player))
    act(() => void sound!.dispatchEvent(new Event('error')))
    expect(within(player).getByRole('alert')).toHaveTextContent(words.lost)
    await user.click(button(words.play, player))
    expect(within(player).queryByRole('alert')).not.toBeInTheDocument()
    expect(playing).toBe(true)
    await act(() => router.navigate('/learning'))
    await waitFor(() => expect(playing).toBe(false))
    expect(sound).not.toHaveAttribute('src')
  })
})

describe('a video of which only the words were kept', () => {
  const VIDEO = { sound: false, address: 'https://www.youtube.com/watch?v=abc123', name: 'Fotosintez' }

  it('is opened on the web at the same moment', async () => {
    const { user, player, scale } = await openLesson(VIDEO)
    expect(within(player).queryByRole('button', { name: words.play })).not.toBeInTheDocument()
    act(() => scale.focus())
    await user.keyboard('{PageUp}{PageUp}{PageUp}{ArrowRight}')
    expect(within(player).getByRole('link', { name: words.onWeb('0:35') })).toHaveAttribute('href', 'https://www.youtube.com/watch?v=abc123&t=35s')
    expect(still(player)).toBe('second')
    expect(within(reader()).getByTitle(words.onWeb('0:40'))).toHaveAttribute('href', 'https://www.youtube.com/watch?v=abc123&t=40s')
    // Nothing happens when its text is clicked.
    await user.click(within(reader()).getByText('Suv dengizdan bugʻlanadi.'))
    expect(useSound.getState()).toMatchObject({ ms: 35_000, playing: false })
  })

  it('is known by its words, even if nobody has looked at it', async () => {
    const gaps: Source['gaps'] = [{ what: 'time', why: 'not_seen', count: 1, ranges: [[0, 100_000]], names: [] }]
    await openLesson({ ...VIDEO, gaps }, { pictures: [] })
    expect(screen.getByText(`${en.learning.gapFilm} (0:00–1:40): ${en.learning.gapWhy.not_seen}`)).toBeInTheDocument()
    expect(lostParts({ ...LESSON, gaps })).toEqual([])
    // Without a word in it, nothing is known at all.
    expect(lostParts({ ...LESSON, gaps, passages: 0 })).toEqual([[0, 1]])
  })

  it('needs no pictures', async () => {
    const { player } = await openLesson(VIDEO, { pictures: [] })
    expect(player.querySelector('img')).toBeNull()
    expect(within(player).getByRole('link', { name: words.onWeb('0:00') })).toBeInTheDocument()
  })
})
