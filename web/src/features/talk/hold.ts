import { createContext } from 'react'

/** Keeps a message in its place while the conversation after it is replaced. */
export const HoldContext = createContext<(index: string) => void>(() => undefined)
