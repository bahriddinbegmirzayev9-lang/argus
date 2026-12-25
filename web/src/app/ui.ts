import { create } from 'zustand'

type Overlay = 'commands' | 'shortcuts' | 'sections' | null

interface Message {
  text: string
  /** What can be done about it, for example to take it back. */
  action?: { label: string; run: () => void }
}

interface Ui {
  overlay: Overlay
  open: (overlay: Overlay) => void
  /** A short message about something that has no place of its own on the page. */
  message: Message | null
}

export const useUi = create<Ui>()((set) => ({
  overlay: null,
  open: (overlay) => set({ overlay }),
  message: null,
}))

const MESSAGE_MS = 7000
let hide = 0

export function say(text: string, action?: Message['action']) {
  window.clearTimeout(hide)
  useUi.setState({ message: { text, action } })
  hide = window.setTimeout(() => useUi.setState({ message: null }), MESSAGE_MS)
}

/** The field that “/” goes to: the message, or the search among conversations. */
export const MAIN_FIELD_ID = 'main-field'
