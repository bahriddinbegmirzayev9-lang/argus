import type { ReactNode } from 'react'
import type { Fragment } from '../api/client'
import { MAIN_FIELD_ID } from '../app/ui'
import { useT } from '../i18n'
import { IconButton } from './controls'
import { Icon, type IconName } from './Icon'
import css from './SearchField.module.css'

/** The main field of a page with things to look through. */
export function SearchField({
  label,
  value,
  onChange,
  icon = 'search',
  longest = 200,
  children,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  icon?: IconName
  longest?: number
  /** More controls, beside the field or below it on a narrow screen. */
  children?: ReactNode
}) {
  const t = useT()
  return (
    <div className={`${css.search} glass`}>
      <label>
        <Icon name={icon} />
        <input
          id={MAIN_FIELD_ID}
          type="text"
          role="searchbox"
          aria-label={label}
          placeholder={label}
          autoComplete="off"
          spellCheck={false}
          maxLength={longest}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== 'Escape' || !value) return
            e.stopPropagation()
            onChange('')
          }}
        />
        {value && <IconButton icon="close" label={t.history.clear} onClick={() => onChange('')} />}
      </label>
      {children}
    </div>
  )
}

/** Text with the parts that match a search standing out. */
export const Marked = ({ parts }: { parts: readonly Fragment[] }) =>
  parts.map((part, i) => (part.hit ? <mark key={i} className={css.hit}>{part.text}</mark> : part.text))
