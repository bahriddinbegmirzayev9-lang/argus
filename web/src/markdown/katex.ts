import katex from 'katex'
import 'katex/dist/katex.min.css'

// Loaded only when an answer contains a formula.

/** Draws a formula into the element. False if it could not be understood. */
export function draw(target: HTMLElement, tex: string, display: boolean): boolean {
  try {
    // `trust` stays off: a formula must not be able to link, load pictures or set attributes.
    katex.render(tex, target, { displayMode: display, trust: false, strict: false, maxExpand: 500, maxSize: 40 })
    return true
  } catch {
    return false
  }
}
