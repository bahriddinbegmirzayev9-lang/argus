/** Closer to the end than this, in pixels, counts as being there. */
const NEAR = 48
/** After a jump, content still settles: fonts, formulas and pictures arrive, and folded turns unfold. */
const SETTLE_MS = 900
const GLIDE_MS = 110

/** Where the view should be. It is asked for again whenever the text changes size. */
interface Aim {
  place: () => number
  /** From then on the view stays where it is. */
  until: number
  instant: boolean
}

/**
 * Where the reader is in a conversation.
 *
 * A new question moves to the top and the answer grows below it, so the text never moves under the
 * reader's eyes. The view follows the end only after the reader has gone there, or while the assistant
 * does something, and stops as soon as they move up.
 */
export class ThreadScroll {
  private readonly view: HTMLElement
  private readonly content: HTMLElement
  private readonly report: (away: boolean) => void
  private readonly sizes: ResizeObserver
  private aim: Aim | null = null
  private top = 0
  private width = 0
  /** Where the words after the last step begin in the text. */
  private begins: number | null = null
  private frame = 0
  private away = false
  private held: { index: string; top: number } | null = null
  /** The reader has gone up since the last question, so they are reading something else. */
  private elsewhere = false
  /** Set for people who do not want motion. */
  calm = false

  constructor(view: HTMLElement, content: HTMLElement, report: (away: boolean) => void) {
    this.view = view
    this.content = content
    this.report = report
    view.addEventListener('scroll', this.onScroll, { passive: true })
    view.addEventListener('wheel', this.onWheel, { passive: true })
    view.addEventListener('touchstart', this.release, { passive: true })
    view.addEventListener('pointerdown', this.onPointer)
    view.addEventListener('focusin', this.release)
    view.addEventListener('keydown', this.onKey)
    this.sizes = new ResizeObserver(this.onSize)
    this.sizes.observe(content)
    this.sizes.observe(view)
  }

  dispose() {
    cancelAnimationFrame(this.frame)
    this.sizes.disconnect()
    this.view.removeEventListener('scroll', this.onScroll)
    this.view.removeEventListener('wheel', this.onWheel)
    this.view.removeEventListener('touchstart', this.release)
    this.view.removeEventListener('pointerdown', this.onPointer)
    this.view.removeEventListener('focusin', this.release)
    this.view.removeEventListener('keydown', this.onKey)
  }

  /** For a conversation that was just opened: its end, or the last question if its answer is still unread. */
  open(unread = false) {
    this.elsewhere = false
    this.goTo({ place: unread ? this.last : this.end, until: performance.now() + SETTLE_MS, instant: true })
  }

  /** Moves the last question to the top. */
  showLast() {
    this.elsewhere = false
    this.goTo({ place: this.last, until: performance.now() + SETTLE_MS, instant: false })
  }

  /** Shows one message, a little below the top. */
  show(message: HTMLElement) {
    const place = () => {
      const offset = message.getBoundingClientRect().top - this.view.getBoundingClientRect().top
      return this.view.scrollTop + offset - this.view.clientHeight * 0.18
    }
    this.goTo({ place, until: performance.now() + SETTLE_MS, instant: true })
  }

  /** Goes to the end and stays there while text is added. */
  toEnd() {
    this.elsewhere = false
    this.goTo({ place: this.end, until: Infinity, instant: false })
  }

  /** Keeps in sight what the assistant is doing, or asks. What it writes afterwards stays where it begins. */
  watch() {
    if (!this.elsewhere && !this.following) this.goTo({ place: this.latest, until: Infinity, instant: false })
  }

  move(by: number) {
    this.takeOver(by)
    this.view.scrollBy({ top: by, behavior: 'instant' })
  }

  /** Page up and page down. */
  page(direction: 1 | -1) {
    this.takeOver(direction)
    this.view.scrollBy({ top: direction * this.view.clientHeight * 0.85, behavior: this.calm ? 'instant' : 'smooth' })
  }

  /** Remembers where a message is, for a change that replaces what comes after it. */
  hold(index: string) {
    const top = this.find(index)?.getBoundingClientRect().top
    this.held = top === undefined ? null : { index, top }
  }

  /** Puts the held message back where it was. */
  restore() {
    const { held } = this
    this.held = null
    const now = held && this.find(held.index)?.getBoundingClientRect().top
    if (typeof now !== 'number') return
    this.release()
    this.view.scrollTop += now - held!.top
  }

  private find(index: string) {
    return this.content.querySelector<HTMLElement>(`[data-index="${index}"]`)
  }

  private get lastTurn() {
    return this.content.lastElementChild as HTMLElement | null
  }

  private readonly end = () => this.view.scrollHeight - this.view.clientHeight

  private readonly last = () => this.lastTurn?.offsetTop ?? this.end()

  private beginning() {
    const words = this.lastTurn?.querySelector<HTMLElement>('[data-last-words]')
    if (!words) return null
    return this.view.scrollTop + words.getBoundingClientRect().top - this.view.getBoundingClientRect().top
  }

  /** The end, as long as nothing was written after the last step. Else the beginning of that, near the top. */
  private readonly latest = () => {
    const begins = this.beginning()
    return begins === null ? this.end() : begins - this.view.clientHeight * 0.18
  }

  private get following() {
    return this.aim?.place === this.end && this.aim.until === Infinity
  }

  private readonly release = () => {
    this.aim = null
  }

  private leave() {
    this.elsewhere = true
    this.release()
  }

  /** The reader moves by themselves. Only going further down agrees with following the end. */
  private takeOver(by: number) {
    if (by < 0) this.leave()
    else if (!this.following) this.release()
  }

  private readonly onWheel = (e: WheelEvent) => this.takeOver(e.deltaY)

  /** The scroll bar belongs to the view itself, everything else in it to the messages. */
  private readonly onPointer = (e: PointerEvent) => {
    if (e.target === this.view) this.release()
  }

  private readonly onKey = (e: KeyboardEvent) => {
    if (['ArrowUp', 'PageUp', 'Home'].includes(e.key)) this.takeOver(-1)
    if (['ArrowDown', 'PageDown', 'End', ' '].includes(e.key)) this.takeOver(1)
  }

  private readonly onScroll = () => {
    const { scrollTop } = this.view
    const rest = this.end() - scrollTop
    // As long as there is an aim, it was not the reader who moved: the browser does it too when something above
    // the text changes its size.
    if (!this.aim) {
      if (scrollTop < this.top - 1 && rest > NEAR) this.elsewhere = true
      // The last turn always fills the view. Its end means something only once the answer is longer.
      else if (scrollTop > this.top && rest < NEAR && (this.lastTurn?.offsetHeight ?? 0) > this.view.clientHeight + 2) {
        this.elsewhere = false
        this.aim = { place: this.end, until: Infinity, instant: false }
      }
    }
    this.top = scrollTop
    this.measure()
  }

  /** The steps above an answer fold together once it is finished. Whoever reads it must not lose their line. */
  private keepLine() {
    const { begins, view } = this
    const now = this.beginning()
    if (begins === null || now === null || this.following || view.clientWidth !== this.width) return
    const reads = begins - this.top < view.clientHeight * 0.4
    // Some browsers have moved the text back already. A text that became shorter can have moved it only partly.
    const moved = view.scrollTop !== this.top && view.scrollTop < this.end() - 1
    if (reads && !moved && Math.abs(now - begins) >= 1) this.put(this.top + now - begins)
  }

  private readonly onSize = () => {
    this.keepLine()
    if (this.aim && performance.now() > this.aim.until) this.release()
    if (this.aim) this.goTo(this.aim)
    else this.measure()
  }

  private goTo(aim: Aim) {
    this.aim = aim
    if (aim.instant || this.calm) {
      this.put(aim.place())
      this.measure()
      return
    }
    if (this.frame) return
    let before = performance.now()
    const step = (now: number) => {
      const to = this.aim && Math.min(this.aim.place(), this.end())
      const rest = to === null ? 0 : to - this.view.scrollTop
      if (Math.abs(rest) < 1) {
        this.frame = 0
        this.measure()
        return
      }
      const part = 1 - Math.exp(-(now - before) / GLIDE_MS)
      before = now
      this.put(this.view.scrollTop + Math.sign(rest) * Math.max(1, Math.abs(rest) * part))
      this.frame = requestAnimationFrame(step)
    }
    this.frame = requestAnimationFrame(step)
  }

  /** Scrolls without taking it for a movement of the reader. */
  private put(top: number) {
    this.top = Math.min(this.end(), Math.max(0, top))
    this.view.scrollTop = top
    this.top = this.view.scrollTop
    this.begins = this.beginning()
  }

  private measure() {
    this.width = this.view.clientWidth
    this.begins = this.beginning()
    const away = this.end() - this.view.scrollTop > NEAR
    if (away !== this.away) this.report((this.away = away))
  }
}
