import { useCallback, useEffect, useState, useSyncExternalStore, type RefCallback } from 'react'
import { useNavigate } from 'react-router'
import { modelsBusy } from '../chat/activity'
import { useAssistant } from '../state/assistant'
import { useSettings } from '../state/settings'
import { stopEverything } from './control'
import { destinations } from './destinations'
import { MAIN_FIELD_ID, useUi } from './ui'

export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (notify) => {
      const list = window.matchMedia(query)
      list.addEventListener('change', notify)
      return () => list.removeEventListener('change', notify)
    },
    () => window.matchMedia(query).matches,
  )
}

/** The user's own choice wins; otherwise the operating system decides. */
export function useReducedMotion(): boolean {
  const system = useMediaQuery('(prefers-reduced-motion: reduce)')
  const choice = useSettings((s) => s.motion)
  return choice === 'system' ? system : choice === 'reduced'
}

/** Re-renders every second while the page is open, and returns the time. */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])
  return now
}

const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))

/** Time allowed between G and the letter that follows it. */
const SEQUENCE_MS = 1500

export function useShortcuts() {
  const navigate = useNavigate()
  useEffect(() => {
    let goAt = 0
    const onKey = (e: KeyboardEvent) => {
      const { overlay, open } = useUi.getState()
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.code === 'KeyK') {
        e.preventDefault()
        open(overlay === 'commands' ? null : 'commands')
        return
      }
      // An open dialog handles its own keys.
      if (overlay || e.ctrlKey || e.metaKey || e.altKey) return
      if (e.key === 'Escape') {
        const { state, preview } = useAssistant.getState()
        const reading = state === 'learning' && !modelsBusy()
        if ((state !== 'idle' && !reading) || preview) stopEverything({ library: false, camera: false })
        return
      }
      if (isTyping(e.target) || e.repeat) return
      if (e.key === '?') {
        e.preventDefault()
        open('shortcuts')
        return
      }
      const field = document.getElementById(MAIN_FIELD_ID)
      if (e.key === '/' && field) {
        e.preventDefault()
        field.focus()
        return
      }
      if (e.timeStamp - goAt < SEQUENCE_MS) {
        goAt = 0
        // Compare physical keys, so this also works on a Cyrillic layout.
        const pressed = e.code === 'Comma' ? ',' : e.code.replace('Key', '').toLowerCase()
        const to = destinations().find((d) => d.key === pressed)
        if (to) {
          e.preventDefault()
          void navigate(to.path)
        }
        return
      }
      if (e.code === 'KeyG') goAt = e.timeStamp
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [navigate])
}

/** Whether an element can be seen, wholly or in part. One that is not there yet is not missed. */
export function useInView(): [ref: RefCallback<Element>, seen: boolean] {
  const [seen, setSeen] = useState(true)
  const ref = useCallback<RefCallback<Element>>((element) => {
    if (!element) return
    const observer = new IntersectionObserver((entries) => setSeen(entries.at(-1)!.isIntersecting))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return [ref, seen]
}
