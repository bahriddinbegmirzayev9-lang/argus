import { useLayoutEffect, useRef, type RefObject, type TextareaHTMLAttributes } from 'react'
import { useMediaQuery } from '../../app/hooks'

const GROWS_BY_ITSELF = typeof CSS !== 'undefined' && CSS.supports?.('field-sizing', 'content')

interface Props extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  field?: RefObject<HTMLTextAreaElement | null>
  onSubmit: () => void
}

/**
 * A text field that grows with its text. Enter sends and Shift+Enter starts a new line. On a touch
 * keyboard, which has no Shift+Enter, Enter starts a new line and the button sends.
 */
export function MessageField({ field, onSubmit, onKeyDown, value, ...rest }: Props) {
  const own = useRef<HTMLTextAreaElement>(null)
  const ref = field ?? own
  const touch = useMediaQuery('(pointer: coarse)')
  useLayoutEffect(() => {
    const element = ref.current
    if (GROWS_BY_ITSELF || !element) return
    element.style.height = 'auto'
    element.style.height = `${element.scrollHeight}px`
  }, [ref, value])
  return (
    <textarea
      ref={ref}
      rows={1}
      value={value}
      enterKeyHint={touch ? 'enter' : 'send'}
      onKeyDown={(e) => {
        onKeyDown?.(e)
        // Enter may also only confirm a character of an input method.
        if (e.defaultPrevented || e.key !== 'Enter' || e.nativeEvent.isComposing) return
        if (e.shiftKey || (touch && !e.ctrlKey && !e.metaKey)) return
        e.preventDefault()
        onSubmit()
      }}
      {...rest}
    />
  )
}
