import { useId, useState } from 'react'
import { useNavigate } from 'react-router'
import { Icon } from '../design/Icon'
import { useT } from '../i18n'
import css from './CommandField.module.css'
import type { Handed } from '../features/creator/Creator'
import { isAddress, lessonsIn } from '../features/learning/understand'
import { bring } from '../state/teaching'
import { ask, matchCommands, useCommands, type Command } from './commands'
import { pathOf } from './destinations'
import { hasExtras } from './extras'
import { useMediaQuery } from './hooks'

/** Type to find a command, Enter to run it. Anything typed can also be asked as a question. */
export function CommandField({ onDone }: { onDone: () => void }) {
  const t = useT()
  const navigate = useNavigate()
  const commands = useCommands()
  const [text, setText] = useState('')
  const [index, setIndex] = useState(0)
  const listId = useId()
  const narrow = useMediaQuery('(max-width: 640px)')

  const typed = text.trim()
  // Whatever is typed can also be asked, or said to change the assistant.
  const learn: Command = {
    id: 'learn',
    label: t.commands.learn(typed),
    icon: 'learning',
    search: '',
    run: () => {
      bring(lessonsIn(typed))
      void navigate(pathOf('learning'))
    },
  }
  // "menyu.md" could be an address too, but hardly is one.
  const certain = /^(?:https?:\/\/|www\.)/i.test(typed)
  const words: Command[] = typed
    ? [
        ...(isAddress(typed) && certain ? [learn] : []),
        { id: 'ask', label: t.commands.ask(typed), icon: 'conversations', search: '', run: () => void ask(typed, navigate) },
        ...(isAddress(typed) && !certain ? [learn] : []),
        {
          id: 'change',
          label: t.commands.change(typed),
          icon: 'creator',
          search: '',
          run: () => void navigate(pathOf('creator'), { state: { say: typed } satisfies Handed }),
        },
      ]
    : []
  const options = [...matchCommands(commands, text), ...words.filter(({ id }) => id === 'ask' || hasExtras())]
  const current = Math.min(index, options.length - 1)

  const run = (command: Command | undefined) => {
    if (!command) return
    onDone()
    command.run()
  }

  const onKeyDown = (e: React.KeyboardEvent) => {
    // Leave Enter alone while an input method is composing a character.
    if (e.nativeEvent.isComposing) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const step = e.key === 'ArrowDown' ? 1 : -1
      const next = (current + step + options.length) % options.length
      setIndex(next)
      document.getElementById(`${listId}-${next}`)?.scrollIntoView({ block: 'nearest' })
    } else if (e.key === 'Enter') {
      e.preventDefault()
      run(options[current])
    }
  }

  return (
    <>
      <div className={css.field}>
        <Icon name="search" />
        <input
          type="text"
          role="combobox"
          aria-expanded="true"
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={`${listId}-${current}`}
          aria-label={t.commands.placeholderShort}
          placeholder={narrow ? t.commands.placeholderShort : t.commands.placeholder}
          autoComplete="off"
          spellCheck={false}
          data-focus
          value={text}
          onChange={(e) => {
            setText(e.target.value)
            setIndex(0)
          }}
          onKeyDown={onKeyDown}
        />
      </div>
      <ul role="listbox" id={listId} aria-label={t.commands.results} className={css.list}>
        {options.map((c, i) => (
          <li
            key={c.id}
            id={`${listId}-${i}`}
            role="option"
            aria-selected={i === current}
            className={css.option}
            onPointerMove={() => i !== index && setIndex(i)}
            onClick={() => run(c)}
          >
            <Icon name={c.icon} size={18} />
            <span className={css.label}>{c.label}</span>
          </li>
        ))}
      </ul>
    </>
  )
}
