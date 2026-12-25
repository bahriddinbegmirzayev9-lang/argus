import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { IconButton } from '../design/controls'
import { useCopy } from '../design/useCopy'
import { useT } from '../i18n'
import css from './markdown.module.css'

type Highlighter = typeof import('./highlight')
let loaded: Highlighter | null = null

/** Colouring takes time, so very long code stays plain, and long code waits until it is complete. */
const LONGEST = 120_000
const LONGEST_WRITING = 16_000

function useHighlight(code: string, language: string | null, writing: boolean): ReactNode {
  const [module, setModule] = useState<Highlighter | null>(loaded)
  const wanted = language !== null && code.length <= (writing ? LONGEST_WRITING : LONGEST)
  useEffect(() => {
    if (!wanted || module) return
    let current = true
    import('./highlight').then(
      (m) => {
        loaded = m
        if (current) setModule(m)
      },
      () => undefined, // Plain code stays on screen.
    )
    return () => {
      current = false
    }
  }, [wanted, module])
  return useMemo(() => (wanted && module?.highlight(code, language)) || code, [code, language, module, wanted])
}

export function CodeBlock({
  code,
  language,
  writing,
  children,
}: {
  code: string
  language: string | null
  writing: boolean
  children?: ReactNode
}) {
  const t = useT()
  const [copied, copy] = useCopy()
  const shown = useHighlight(code, language, writing)
  return (
    <figure className={css.code}>
      <figcaption>
        <span>{language ?? t.chat.code}</span>
        <IconButton
          icon={copied === 'copied' ? 'check' : 'copy'}
          label={copied === 'copied' ? t.chat.copied : copied === 'failed' ? t.chat.copyFailed : t.chat.copyCode}
          onClick={() => copy(code)}
        />
      </figcaption>
      {/* Focusable, so that wide code can be scrolled with the keyboard. */}
      <pre tabIndex={0} aria-label={language ?? t.chat.code}>
        <code>{shown}</code>
        {children}
      </pre>
    </figure>
  )
}
