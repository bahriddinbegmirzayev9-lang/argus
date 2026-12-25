import { useEffect, useId, useRef, useState, type ComponentPropsWithRef, type CSSProperties, type KeyboardEvent, type ReactNode } from 'react'
import { useT } from '../i18n'
import css from './controls.module.css'
import { Icon, type IconName } from './Icon'

const cx = (...names: (string | false | undefined)[]) => names.filter(Boolean).join(' ')

interface ButtonProps extends ComponentPropsWithRef<'button'> {
  icon?: IconName
  active?: boolean
  quiet?: boolean
}

export function Button({ icon, active, quiet, className, children, ...rest }: ButtonProps) {
  return (
    <button type="button" className={cx(css.button, active && css.active, quiet && css.quiet, className)} {...rest}>
      {icon && <Icon name={icon} size={18} />}
      {children}
    </button>
  )
}

/** A link that looks like a button, for files that the browser saves. */
export function SaveLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a className={css.button} href={href} download>
      <Icon name="download" size={18} />
      {children}
    </a>
  )
}

/** A button with only an icon always needs a name. */
export function IconButton({
  icon,
  label,
  active,
  quiet = true,
  className,
  ...rest
}: ButtonProps & { icon: IconName; label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={cx(css.button, css.icon, quiet && css.quiet, active && css.active, className)}
      {...rest}
    >
      <Icon name={icon} />
    </button>
  )
}

export function Segmented<T extends string | number>({
  label,
  value,
  options,
  disabled,
  even,
  onChange,
}: {
  label: string
  value: T
  options: readonly { value: T; label: string }[]
  disabled?: boolean
  /** For more than fit beside each other: they stand in even rows, so that none is left alone in the last one. */
  even?: boolean
  onChange: (value: T) => void
}) {
  const name = useId()
  return (
    <fieldset className={cx(css.segmented, even && css.even)} disabled={disabled}>
      <legend className="visually-hidden">{label}</legend>
      {options.map((o) => (
        <label key={o.value} className={css.segment}>
          <input type="radio" name={name} checked={o.value === value} onChange={() => onChange(o.value)} />
          <span>{o.label}</span>
        </label>
      ))}
    </fieldset>
  )
}

export function Switch({
  checked,
  onChange,
  disabled,
  ...name
}: {
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
} & ({ labelledBy: string } | { label: string })) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-labelledby={'labelledBy' in name ? name.labelledBy : undefined}
      aria-label={'label' in name ? name.label : undefined}
      title={'label' in name ? name.label : undefined}
      disabled={disabled}
      className={css.switch}
      onClick={() => onChange(!checked)}
    />
  )
}

/** A value between two ends. It is written out as well, because the place of a knob says little. */
export function Slider({
  label,
  hint,
  value,
  range: [least, most],
  step,
  shown,
  onChange,
  onDone,
}: {
  label: string
  hint?: string
  value: number
  range: readonly [number, number]
  step: number
  shown: string
  onChange: (value: number) => void
  /** Once the user has let go, for what takes a while. */
  onDone?: () => void
}) {
  const id = useId()
  return (
    <div className={css.slider}>
      <label htmlFor={id}>{label}</label>
      <output htmlFor={id}>{shown}</output>
      <input
        id={id}
        type="range"
        min={least}
        max={most}
        step={step}
        value={value}
        aria-valuetext={shown}
        aria-describedby={hint ? `${id}-hint` : undefined}
        style={{ '--at': `${((value - least) / (most - least)) * 100}%` } as CSSProperties}
        onChange={(e) => onChange(Number(e.target.value))}
        onPointerUp={onDone}
        onKeyUp={onDone}
      />
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  )
}

/** A choice that belongs to something the user is about to confirm. */
export function Check({
  checked,
  onChange,
  children,
}: {
  checked: boolean
  onChange: (checked: boolean) => void
  children: ReactNode
}) {
  return (
    <label className={css.check}>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span aria-hidden="true">
        <Icon name="check" size={15} />
      </span>
      <div>{children}</div>
    </label>
  )
}

export function TextField({ className, ...rest }: ComponentPropsWithRef<'input'>) {
  return <input type="text" autoComplete="off" className={cx(css.input, className)} {...rest} />
}

/** For text of any length. It grows with what is written. */
/** With `sentence`, for a text of a line or two, Enter submits its form and Shift+Enter starts a new line. */
export function TextBox({
  className,
  sentence,
  onKeyDown,
  ...rest
}: ComponentPropsWithRef<'textarea'> & { sentence?: boolean }) {
  return (
    <textarea
      rows={2}
      className={cx(css.input, css.box, className)}
      enterKeyHint={sentence ? 'done' : undefined}
      onFocus={(e) => {
        // Otherwise writing would go on before the text that is there.
        if (rest.autoFocus) e.currentTarget.setSelectionRange(e.currentTarget.value.length, e.currentTarget.value.length)
      }}
      onKeyDown={(e) => {
        onKeyDown?.(e)
        // Enter may also only confirm a character of an input method.
        if (!sentence || e.defaultPrevented || e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
        e.preventDefault()
        e.currentTarget.form?.requestSubmit()
      }}
      {...rest}
    />
  )
}

export const Key = ({ children }: { children: ReactNode }) => <kbd className={css.key}>{children}</kbd>

export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={css.select} {...props} />
}

/** One of a few named values. */
export function Chosen<T extends string>({
  label,
  value,
  names,
  disabled,
  onChange,
}: {
  label: string
  value: T
  names: Readonly<Record<T, string>>
  disabled?: boolean
  onChange: (value: T) => void
}) {
  return (
    <Select aria-label={label} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value as T)}>
      {(Object.keys(names) as T[]).map((name) => (
        <option key={name} value={name}>
          {names[name]}
        </option>
      ))}
    </Select>
  )
}

/**
 * Built on the native dialog, which handles Escape, the backdrop and keeping the focus inside.
 * An element with `data-focus` gets the focus first. `autoFocus` comes too early: React uses it
 * before the dialog is shown.
 */
export function Dialog({
  open,
  onClose,
  title,
  hideTitle,
  wide,
  children,
}: {
  open: boolean
  onClose: () => void
  title: string
  hideTitle?: boolean
  /** For pictures and documents. */
  wide?: boolean
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const t = useT()
  // Every row of a list can have some. One that was never opened is not in the page at all.
  const [needed, setNeeded] = useState(open)
  if (open && !needed) setNeeded(true)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) {
      d.showModal()
      d.querySelector<HTMLElement>('[data-focus]')?.focus()
    }
    if (!open && d.open) d.close()
  }, [open])
  useEffect(() => {
    if (!open) return
    return () => {
      window.setTimeout(() => {
        // What had opened it may be gone, such as the menu of something that was just deleted.
        if (document.activeElement !== document.body) return
        document.querySelector<HTMLElement>('main h1')?.focus({ preventScroll: true })
      })
    }
  }, [open])
  if (!needed) return null
  return (
    <dialog
      ref={ref}
      className={cx(css.dialog, wide && css.wide, 'glass')}
      aria-label={title}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      {open && (
        <div className={css.dialogBody}>
          {!hideTitle && (
            <div className={css.dialogHead}>
              <h2 style={{ font: 'inherit' }}>{title}</h2>
              <IconButton icon="close" label={t.shell.close} onClick={onClose} />
            </div>
          )}
          {children}
        </div>
      )}
    </dialog>
  )
}

const EDGE = 10
const GAP = 8

/** Puts a panel beside an element, on the side where there is more room. */
export function placeBeside(panel: HTMLElement, element: Element) {
  const from = element.getBoundingClientRect()
  const { style } = panel
  const above = from.top > window.innerHeight - from.bottom
  style.top = above ? 'auto' : `${from.bottom + GAP}px`
  style.bottom = above ? `${window.innerHeight - from.top + GAP}px` : 'auto'
  style.maxHeight = `${(above ? from.top : window.innerHeight - from.bottom) - GAP - EDGE}px`
  const toLeft = from.left + from.width / 2 > window.innerWidth / 2
  style.left = toLeft ? 'auto' : `${Math.max(EDGE, from.left)}px`
  style.right = toLeft ? `${Math.max(EDGE, window.innerWidth - from.right)}px` : 'auto'
}

/** The width of a panel is known only once it is shown. On a narrow screen it may have to move back into view. */
export function keepInView(panel: HTMLElement) {
  const box = panel.getBoundingClientRect()
  const furthest = `${Math.max(EDGE, window.innerWidth - EDGE - box.width)}px`
  if (box.right > window.innerWidth - EDGE) panel.style.left = furthest
  else if (box.left < EDGE) panel.style.right = furthest
}

const STEPS: Partial<Record<string, number>> = { ArrowDown: 1, ArrowUp: -1 }

/** The arrow keys go through the choices, as in any menu. Fields among them keep the keys for themselves. */
function walk(e: KeyboardEvent, panel: HTMLElement) {
  const step = STEPS[e.key]
  const from = e.target as HTMLElement
  const choices = [...panel.querySelectorAll<HTMLElement>('[data-choice]:not(:disabled)')]
  const at = choices.indexOf(from)
  if (!step || (at < 0 && panel.contains(from))) return
  e.preventDefault()
  choices.at(at < 0 ? Math.min(step, 0) : (at + step) % choices.length)?.focus()
}

/**
 * A small panel beside the button that opens it. Built on the native popover, which handles Escape,
 * clicks elsewhere and stacking.
 */
export function Popover({
  label,
  button,
  className,
  children,
}: {
  label: string
  /** Receives the attribute that connects the button to the panel. */
  button: (opens: { popoverTarget: string }) => ReactNode
  className?: string
  children: (close: () => void) => ReactNode
}) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const anchor = useRef<HTMLSpanElement>(null)
  return (
    <span
      ref={anchor}
      className={css.anchor}
      onKeyDown={(e) => {
        const panel = open && document.getElementById(id)
        if (panel) walk(e, panel)
      }}
    >
      {button({ popoverTarget: id })}
      <div
        id={id}
        popover="auto"
        role="group"
        aria-label={label}
        className={cx(css.popover, 'glass', className)}
        onBeforeToggle={(e) => {
          if (e.newState !== 'open') return
          const button = anchor.current?.firstElementChild
          if (button) placeBeside(e.currentTarget, button)
          setOpen(true)
        }}
        onToggle={(e) => (e.newState === 'open' ? keepInView(e.currentTarget) : setOpen(false))}
      >
        {open && children(() => document.getElementById(id)?.hidePopover())}
      </div>
    </span>
  )
}

/** One choice in a popover. */
export function Choice({ icon, danger, className, children, ...rest }: ButtonProps & { danger?: boolean }) {
  return (
    <button type="button" data-choice className={cx(css.choice, danger && css.danger, className)} {...rest}>
      {icon && <Icon name={icon} size={18} />}
      {children}
    </button>
  )
}
