import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach } from 'vitest'

// The tests see everything that Argus can have. `extras.test.tsx` looks at what is left without it.
beforeEach(() => {
  document.documentElement.dataset.extras = 'on'
})

// jsdom cannot draw. Null is what a browser without WebGL returns.
HTMLCanvasElement.prototype.getContext = () => null

// jsdom has no layout, dialogs or popovers. These stand-ins do only what the interface relies on.
Element.prototype.scrollIntoView = () => undefined
Element.prototype.scrollBy = () => undefined
window.ResizeObserver = class {
  observe = () => undefined
  unobserve = () => undefined
  disconnect = () => undefined
}
/** Everything can be seen. */
window.IntersectionObserver = class {
  observe = () => undefined
  disconnect = () => undefined
} as unknown as typeof IntersectionObserver
/** A desktop with a mouse. */
window.matchMedia = (query) =>
  ({
    matches: query.includes('min-width'),
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }) as unknown as MediaQueryList

HTMLDialogElement.prototype.showModal = function () {
  this.open = true
  // As a browser does: the first element that can have the focus gets it.
  this.querySelector<HTMLElement>('button, input, a[href], textarea, select')?.focus()
}
HTMLDialogElement.prototype.close = function () {
  if (!this.open) return
  this.open = false
  this.dispatchEvent(new Event('close'))
}

const shown = new Set<HTMLElement>()
function toggle(panel: HTMLElement, open: boolean) {
  if (shown.has(panel) === open) return
  const states = { newState: open ? 'open' : 'closed', oldState: open ? 'closed' : 'open' }
  panel.dispatchEvent(Object.assign(new Event('beforetoggle'), states))
  if (open) shown.add(panel)
  else shown.delete(panel)
  // jsdom's own styles hide every popover that it did not open itself.
  panel.style.display = open ? 'block' : ''
  panel.dispatchEvent(Object.assign(new Event('toggle'), states))
}
HTMLElement.prototype.showPopover = function () {
  toggle(this, true)
}
HTMLElement.prototype.hidePopover = function () {
  toggle(this, false)
}
document.addEventListener('click', (e) => {
  if (e.defaultPrevented) return
  const button = (e.target as Element).closest('[popovertarget]')
  const panel = button && document.getElementById(button.getAttribute('popovertarget')!)
  if (panel) toggle(panel, !shown.has(panel))
})

afterEach(() => {
  cleanup()
  shown.clear()
  localStorage.clear()
  sessionStorage.clear()
})
