import { useState } from 'react'
import { api, type ImportPreview } from '../../api/client'
import { say } from '../../app/ui'
import { Button, Check, Dialog } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { memories } from '../../state/memories'
import { useAct } from '../../state/useAct'
import css from './Memory.module.css'

function Candidates({ preview, onClose }: { preview: ImportPreview; onClose: () => void }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const [left, setLeft] = useState<ReadonlySet<number>>(new Set())
  const { candidates, unreadable } = preview
  const wanted = candidates.filter((candidate, i) => candidate.state === 'new' && !left.has(i))
  const none = !candidates.some((candidate) => candidate.state === 'new')
  const add = () =>
    act(async () => {
      const count = await memories.alter(api.importMemories(wanted.map((candidate) => candidate.memory)))
      onClose()
      say(t.memory.imported(count))
    })
  return (
    <div className={css.dialog}>
      {none && <p>{t.memory.importNone}</p>}
      {candidates.length > 0 && (
        <ul className={css.candidates}>
          {candidates.map(({ memory, state }, i) => (
            <li key={i}>
              {state === 'new' ? (
                <Check
                  checked={!left.has(i)}
                  onChange={(take) => setLeft(new Set(take ? [...left].filter((n) => n !== i) : [...left, i]))}
                >
                  {memory.text}
                </Check>
              ) : (
                <div>
                  {/* What looks like a password is not shown either. */}
                  {state === 'known' && memory.text} <small>{t.memory.importStates[state]}</small>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {unreadable > 0 && <p>{t.memory.importUnreadable(unreadable)}</p>}
      {failed && (
        <p role="alert" className={css.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <div className={css.confirm}>
        <Button data-focus onClick={onClose}>
          {none ? t.shell.close : t.chat.cancel}
        </Button>
        {!none && (
          <Button icon="check" disabled={busy || wanted.length === 0} onClick={() => void add()}>
            {t.memory.importAction(wanted.length)}
          </Button>
        )}
      </div>
    </div>
  )
}

/** Shows what is in a file before anything is added from it. */
export function ImportDialog({ preview, onClose }: { preview: ImportPreview | null; onClose: () => void }) {
  const t = useT()
  return (
    <Dialog open={preview !== null} onClose={onClose} title={t.memory.importTitle}>
      {preview && <Candidates preview={preview} onClose={onClose} />}
    </Dialog>
  )
}
