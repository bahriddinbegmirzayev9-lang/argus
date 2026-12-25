import type { ElementContent } from 'hast'
import dart from 'highlight.js/lib/languages/dart'
import dockerfile from 'highlight.js/lib/languages/dockerfile'
import http from 'highlight.js/lib/languages/http'
import latex from 'highlight.js/lib/languages/latex'
import nginx from 'highlight.js/lib/languages/nginx'
import powershell from 'highlight.js/lib/languages/powershell'
import x86asm from 'highlight.js/lib/languages/x86asm'
import { common, createLowlight } from 'lowlight'
import type { ReactNode } from 'react'

// Loaded only when an answer contains code.
const lowlight = createLowlight({ ...common, dart, dockerfile, http, latex, nginx, powershell, x86asm })

const draw = (nodes: ElementContent[]): ReactNode[] =>
  nodes.map((node, i) => {
    if (node.type === 'text') return node.value
    if (node.type !== 'element') return null
    const names = node.properties.className
    return (
      <span key={i} className={Array.isArray(names) ? names.join(' ') : undefined}>
        {draw(node.children)}
      </span>
    )
  })

/** Coloured code, or null for a language that is not known. The language is never guessed. */
export function highlight(code: string, language: string): ReactNode[] | null {
  if (!lowlight.registered(language)) return null
  return draw(lowlight.highlight(language, code).children as ElementContent[])
}
