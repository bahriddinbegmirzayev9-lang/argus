import { useEffect, useState } from 'react'

/** Whoever clicks somewhere just when a question appears must not have answered it. */
const AFTER_MS = 700

export function useArmed(): boolean {
  const [armed, setArmed] = useState(false)
  useEffect(() => {
    const timer = window.setTimeout(() => setArmed(true), AFTER_MS)
    return () => window.clearTimeout(timer)
  }, [])
  return armed
}
