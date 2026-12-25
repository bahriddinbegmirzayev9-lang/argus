import { createCursor, HAND_POINTER } from './cursor'

let under: Element | null = null
const chosen: HTMLSelectElement[] = []

function page(html: string) {
  document.body.innerHTML = html
  const target = document.querySelector('[data-target]')!
  under = target
  const heard: string[] = []
  for (const type of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel', 'mousedown', 'mouseup', 'click', 'input', 'change']) {
    document.body.addEventListener(type, (e) => heard.push(e.type), { signal: over.signal })
  }
  return { target, heard, cursor: createCursor((select) => chosen.push(select)) }
}
let over = new AbortController()

beforeEach(() => {
  over = new AbortController()
  chosen.length = 0
  document.elementFromPoint = () => under
})
afterEach(() => {
  over.abort()
  document.body.innerHTML = ''
})

describe('the pointer of a hand', () => {
  it('clicks as a mouse does, and gives the focus', () => {
    const { target, heard, cursor } = page('<button data-target>Send</button>')
    cursor.move({ x: 40, y: 40 })
    expect(target).toHaveAttribute('data-aimed')
    cursor.press()
    // A finger never keeps quite still.
    cursor.move({ x: 46, y: 44 })
    cursor.release()
    expect(heard).toEqual(['pointermove', 'pointerdown', 'mousedown', 'pointermove', 'pointerup', 'mouseup', 'click'])
    expect(document.activeElement).toBe(target)
  })

  it('clicks nothing once the hand has moved on, but scrolls what lies under it', () => {
    const { heard, cursor, target } = page('<div style="overflow-y: auto"><a href="#there" data-target>There</a></div>')
    const scroller = target.parentElement!
    Object.defineProperties(scroller, { scrollHeight: { value: 900 }, clientHeight: { value: 300 } })
    const scrolled = vi.fn()
    scroller.scrollBy = scrolled
    cursor.move({ x: 40, y: 200 })
    cursor.press()
    cursor.move({ x: 40, y: 150 })
    cursor.move({ x: 41, y: 120 })
    cursor.release()
    expect(heard).not.toContain('click')
    // Up with the hand, down with the page.
    expect(scrolled.mock.calls.map(([to]) => (to as ScrollToOptions).top)).toEqual([50, 30])
  })

  it('pulls the page along with thumb and middle finger, whatever lies there', () => {
    const { heard, cursor, target } = page('<main style="overflow-y: auto"><button data-target>Send</button></main><nav></nav>')
    const scroller = target.parentElement!
    Object.defineProperties(scroller, { scrollHeight: { value: 900 }, clientHeight: { value: 300 } })
    const scrolled = vi.fn()
    scroller.scrollBy = scrolled
    const way = (y: number) => ({ kind: 'grab', phase: 'move', by: { x: 0, y } }) as const
    const end = (phase: 'start' | 'end') => ({ kind: 'grab', phase, by: { x: 0, y: 0 } }) as const
    cursor.move({ x: 40, y: 40 })
    cursor.grab(end('start'))
    cursor.grab(way(-0.1))
    cursor.grab(end('end'))
    cursor.grab(way(-0.1))
    expect(scrolled.mock.calls.map(([to]) => (to as ScrollToOptions).top)).toEqual([expect.closeTo(0.15 * window.innerHeight)])
    // Beside the page, it is still the page that is meant.
    under = document.querySelector('nav')
    cursor.grab(end('start'))
    cursor.grab(way(0.1))
    expect(scrolled).toHaveBeenCalledTimes(2)
    expect(heard).not.toContain('pointerdown')
  })

  it('lets things be carried that can be carried', () => {
    const { target, heard, cursor } = page('<div data-grab><span data-target>Disc</span></div>')
    const seen: number[] = []
    target.addEventListener('pointermove', (e) => {
      const { pointerId, buttons, clientX } = e as PointerEvent
      if (pointerId === HAND_POINTER && buttons === 1) seen.push(clientX)
    })
    cursor.move({ x: 10, y: 10 })
    cursor.press()
    under = document.body
    cursor.move({ x: 60, y: 10 })
    cursor.move({ x: 90, y: 10 })
    cursor.release()
    expect(seen).toEqual([60, 90])
    expect(heard.at(-2)).toBe('pointerup')
    expect(heard).not.toContain('click')
  })

  it('moves a slider to where the hand is, in its own steps', () => {
    const { target, heard, cursor } = page('<input type="range" min="0" max="2" step="0.5" value="0" data-target>')
    target.getBoundingClientRect = () => new DOMRect(100, 0, 200, 20)
    cursor.move({ x: 100, y: 10 })
    cursor.press()
    cursor.move({ x: 208, y: 10 })
    expect((target as HTMLInputElement).value).toBe('1')
    cursor.move({ x: 900, y: 10 })
    cursor.release()
    expect((target as HTMLInputElement).value).toBe('2')
    expect(heard.filter((type) => type === 'input')).toHaveLength(2)
    expect(heard).toContain('change')
  })

  it('has its own way to open a list, as a page cannot open that of the browser', () => {
    const { target, heard, cursor } = page('<select data-target><option>One</option></select>')
    cursor.move({ x: 10, y: 10 })
    cursor.press()
    cursor.release()
    expect(chosen).toEqual([target])
    expect(heard).not.toContain('click')
  })

  it('takes everything back if the hand is gone', () => {
    const { target, heard, cursor } = page('<button data-target>Delete</button>')
    cursor.move({ x: 10, y: 10 })
    cursor.press()
    cursor.cancel()
    cursor.release()
    expect(heard.at(-1)).toBe('pointercancel')
    expect(heard).not.toContain('click')
    expect(target).not.toHaveAttribute('data-aimed')
  })

  it('does not click what was taken away meanwhile', () => {
    const { target, heard, cursor } = page('<button data-target>Gone</button>')
    cursor.move({ x: 10, y: 10 })
    cursor.press()
    target.remove()
    cursor.release()
    expect(heard).not.toContain('click')
  })
})
