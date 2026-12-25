import { ThreadScroll } from './threadScroll'

const VIEW = 500

/** A conversation whose turns have these heights, without a real layout. */
function scene(heights: number[]) {
  const view = document.createElement('div')
  const content = document.createElement('div')
  view.append(content)
  const sum = (to: number) => heights.slice(0, to).reduce((a, b) => a + b, 0)
  const define = (element: HTMLElement, values: Record<string, () => number>) => {
    for (const [name, get] of Object.entries(values)) Object.defineProperty(element, name, { get, configurable: true })
  }
  let top = 0
  const end = () => Math.max(0, sum(heights.length) - VIEW)
  define(view, { scrollHeight: () => sum(heights.length), clientHeight: () => VIEW, clientWidth: () => 700 })
  Object.defineProperty(view, 'scrollTop', {
    get: () => top,
    set: (wanted: number) => {
      const next = Math.min(end(), Math.max(0, wanted))
      if (next === top) return
      top = next
      view.dispatchEvent(new Event('scroll'))
    },
  })
  view.scrollBy = ((by: ScrollToOptions) => void (view.scrollTop += by.top!)) as typeof view.scrollBy
  heights.forEach((_, i) => {
    const turn = document.createElement('section')
    turn.dataset.index = String(i)
    define(turn, { offsetTop: () => sum(i), offsetHeight: () => heights[i]! })
    turn.getBoundingClientRect = () => ({ top: sum(i) - top }) as DOMRect
    content.append(turn)
  })
  let sized: () => void = () => undefined
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(callback: () => void) {
        sized = callback
      }
      observe = () => undefined
      disconnect = () => undefined
    },
  )
  const away = vi.fn()
  const scroll = new ThreadScroll(view, content, away)
  scroll.calm = true
  return {
    view, scroll, away, end,
    turn: (i: number) => content.children[i] as HTMLElement,
    resize(i: number, height: number) {
      heights[i] = height
      sized()
    },
    wheel: (deltaY: number) => {
      view.dispatchEvent(new WheelEvent('wheel', { deltaY }))
      view.scrollTop += deltaY
    },
  }
}

let now = 0
beforeEach(() => {
  now = 1000
  vi.spyOn(performance, 'now').mockImplementation(() => now)
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('the place in a conversation', () => {
  it('opens at the end, and stays there while pictures and formulas settle', () => {
    const s = scene([800, 900])
    s.scroll.open()
    expect(s.view.scrollTop).toBe(1200)
    s.resize(0, 1000)
    expect(s.view.scrollTop).toBe(1400)
  })

  it('opens at the question when its answer has not been read', () => {
    const s = scene([800, 900])
    s.scroll.open(true)
    expect(s.view.scrollTop).toBe(800)
  })

  it('moves a new question to the top and then leaves the reader alone', () => {
    const s = scene([800, 500])
    s.scroll.showLast()
    expect(s.view.scrollTop).toBe(800)
    now += 2000
    s.resize(1, 520)
    s.resize(1, 3000)
    expect(s.view.scrollTop).toBe(800)
    expect(s.away).toHaveBeenLastCalledWith(true)
  })

  it('follows the end once asked to, until the reader moves up', () => {
    const s = scene([800, 900])
    s.scroll.toEnd()
    now += 60_000
    s.resize(1, 1500)
    expect(s.view.scrollTop).toBe(s.end())
    s.wheel(-200)
    const stayed = s.view.scrollTop
    s.resize(1, 2500)
    expect(s.view.scrollTop).toBe(stayed)
    expect(s.away).toHaveBeenLastCalledWith(true)
  })

  it('follows the end again after the reader has scrolled there', () => {
    const s = scene([800, 1500])
    s.view.scrollTop = 900
    s.wheel(5000)
    s.resize(1, 2000)
    expect(s.view.scrollTop).toBe(s.end())
    expect(s.away).toHaveBeenLastCalledWith(false)
  })

  it('does not mistake the filled last turn for the end of a long answer', () => {
    const s = scene([800, 500])
    s.view.scrollTop = 700
    s.view.scrollTop = 800
    s.resize(1, 1400)
    expect(s.view.scrollTop).toBe(800)
  })

  it('keeps the latest step in sight, but not for a reader who has gone up', () => {
    const s = scene([800, 500])
    s.scroll.showLast()
    s.scroll.watch()
    expect(s.view.scrollTop).toBe(800)
    s.resize(1, 700)
    expect(s.view.scrollTop).toBe(1000)
    s.wheel(-300)
    s.scroll.watch()
    s.resize(1, 900)
    expect(s.view.scrollTop).toBe(700)
    // Back at the end, the work is what they want to see again.
    s.scroll.toEnd()
    s.resize(1, 1000)
    expect(s.view.scrollTop).toBe(1300)
  })

  it('lets what is written after the last step stand still where it begins', () => {
    const s = scene([800, 700])
    s.scroll.watch()
    expect(s.view.scrollTop).toBe(1000)
    const words = document.createElement('div')
    words.dataset.lastWords = 'true'
    let begins = 1450
    words.getBoundingClientRect = () => ({ top: begins - s.view.scrollTop }) as DOMRect
    s.turn(1).append(words)
    // There is not enough text yet to bring its beginning near the top.
    s.resize(1, 750)
    expect(s.view.scrollTop).toBe(1050)
    s.resize(1, 2000)
    expect(s.view.scrollTop).toBe(1450 - VIEW * 0.18)
    s.resize(1, 2400)
    expect(s.view.scrollTop).toBe(1450 - VIEW * 0.18)
    // Whoever reads on is not pulled back.
    s.wheel(200)
    s.resize(1, 2600)
    expect(s.view.scrollTop).toBe(1650 - VIEW * 0.18)
    // The steps above the text fold together. The line that is being read stays where it is.
    begins -= 300
    s.resize(1, 2300)
    expect(s.view.scrollTop).toBe(1350 - VIEW * 0.18)
  })

  it('does not glide back when the steps above a finished answer fold together', () => {
    const s = scene([800, 2000])
    const words = document.createElement('div')
    words.dataset.lastWords = 'true'
    let begins = 1450
    words.getBoundingClientRect = () => ({ top: begins - s.view.scrollTop }) as DOMRect
    s.turn(1).append(words)
    s.scroll.watch()
    expect(s.view.scrollTop).toBe(1450 - VIEW * 0.18)
    s.scroll.calm = false
    begins -= 300
    s.resize(1, 1700)
    expect(s.view.scrollTop).toBe(1150 - VIEW * 0.18)
  })

  it('keeps a message where it was when what follows is replaced', () => {
    const s = scene([300, 800, 900])
    s.view.scrollTop = 350
    s.scroll.hold('1')
    const before = s.turn(1).getBoundingClientRect().top
    s.resize(0, 700)
    s.scroll.restore()
    expect(s.turn(1).getBoundingClientRect().top).toBe(before)
  })

  it('glides unless motion is unwanted', async () => {
    vi.mocked(performance.now).mockRestore()
    const s = scene([800, 900])
    s.scroll.calm = false
    s.scroll.toEnd()
    expect(s.view.scrollTop).toBe(0)
    await vi.waitFor(() => expect(s.view.scrollTop).toBeGreaterThan(1198), { timeout: 3000 })
    s.scroll.dispose()
  })
})
