import { use } from 'react'
import type { Message } from '../../api/client'
import { showVersion } from '../../chat/talk'
import { IconButton } from '../../design/controls'
import { useT } from '../../i18n'
import { HoldContext } from './hold'
import css from './thread.module.css'

/** Moves between the versions of an edited question or a repeated answer. */
export function Versions({ message, index, disabled }: { message: Message; index: string; disabled: boolean }) {
  const t = useT()
  const hold = use(HoldContext)
  const { versions } = message
  if (versions.length < 2) return null
  const at = versions.indexOf(message.id)
  const go = (to: number) => {
    const version = versions[to]
    if (!version) return
    hold(index)
    // A refusal is shown beside the message field.
    void showVersion(version).catch(() => undefined)
  }
  return (
    <span className={css.versions} role="group" aria-label={t.chat.version(at + 1, versions.length)}>
      <IconButton icon="chevron" label={t.chat.older} disabled={disabled || at === 0} onClick={() => go(at - 1)} />
      <span className="reading" aria-hidden="true">
        {at + 1}/{versions.length}
      </span>
      <IconButton icon="chevron" label={t.chat.newer} disabled={disabled || at === versions.length - 1} onClick={() => go(at + 1)} />
    </span>
  )
}
