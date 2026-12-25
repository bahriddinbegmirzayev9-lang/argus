import { useId } from 'react'
import type { Permissions } from '../../api/client'
import { Switch } from '../../design/controls'
import { useT, type Dictionary } from '../../i18n'
import { KINDS } from '../../state/permissions'
import css from './Security.module.css'

/** What is allowed for good, as a part of a sentence. */
export const inWords = (t: Dictionary, { always }: Permissions): string =>
  KINDS.filter((kind) => always.includes(kind))
    .map((kind) => t.security.always.kinds[kind].name)
    .map((name) => name.charAt(0).toLocaleLowerCase() + name.slice(1))
    .join(', ')

/** What the user is not asked about any more: one switch for each kind of thing. It only counts with full control. */
export function AllowedForGood({ given, set }: { given: Permissions; set: (wanted: Partial<Permissions>) => void }) {
  const t = useT()
  const id = useId()
  const words = t.security.always
  return (
    <div className={css.forGood} role="group" aria-labelledby={id}>
      <h4 id={id}>{words.title}</h4>
      <p>{words.hint}</p>
      <ul>
        {KINDS.map((kind) => (
          <li key={kind}>
            <div>
              <strong id={`${id}-${kind}`}>{words.kinds[kind].name}</strong>
              <small>{words.kinds[kind].about}</small>
            </div>
            <Switch
              labelledBy={`${id}-${kind}`}
              checked={given.always.includes(kind)}
              disabled={!given.acting}
              onChange={(on) =>
                set({ always: on ? [...given.always, kind] : given.always.filter((other) => other !== kind) })
              }
            />
          </li>
        ))}
      </ul>
      <p>{words.stays}</p>
    </div>
  )
}
