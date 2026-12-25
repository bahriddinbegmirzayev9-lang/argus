import { useEffect, useState } from 'react'
import { api, type FolderAccess, type FolderChoice, type NewFolder } from '../../api/client'
import { Button, Dialog, Segmented } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import css from './Security.module.css'

/** The folders of this computer, one level at a time. Choosing one does not open it yet. */
function Chooser({ path, onPath }: { path: string | null; onPath: (choice: FolderChoice) => void }) {
  const t = useT()
  const [choice, setChoice] = useState<FolderChoice | null>(null)
  const { failed, act } = useAct()
  useEffect(() => {
    const leaving = new AbortController()
    void act(async () => {
      const found = await api.chooseFolder(path, leaving.signal).catch((error: unknown) => {
        if (leaving.signal.aborted) return null
        throw error
      })
      if (!found || leaving.signal.aborted) return
      setChoice(found)
      onPath(found)
    })
    return () => leaving.abort()
  }, [act, path, onPath])
  const look = async (where: string) => {
    const found = await api.chooseFolder(where)
    setChoice(found)
    onPath(found)
  }
  return (
    <div className={css.chooser}>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      {choice && (
        <>
          <p className={css.path}>{choice.path}</p>
          <ul>
            {choice.parent !== null && (
              <li>
                <button type="button" onClick={() => void act(() => look(choice.parent!))}>
                  <span className={css.up}>
                    <Icon name="chevron" size={15} />
                  </span>
                  {t.security.up}
                </button>
              </li>
            )}
            {choice.folders.map((name) => (
              <li key={name}>
                <button type="button" onClick={() => void act(() => look(`${choice.path}/${name}`))}>
                  <Icon name="group" size={17} />
                  {name}
                </button>
              </li>
            ))}
          </ul>
          {choice.folders.length === 0 && <p className={page.muted}>{t.security.noFolders}</p>}
        </>
      )}
    </div>
  )
}

function Form({ onChosen, onClose }: { onChosen: (folder: NewFolder) => void; onClose: () => void }) {
  const t = useT()
  const [choice, setChoice] = useState<FolderChoice | null>(null)
  const [access, setAccess] = useState<FolderAccess>('read')
  /** Nothing is chosen beforehand: it decides whether a company gets to read what is in the folder. */
  const [readers, setReaders] = useState<'local' | 'every' | null>(null)
  return (
    <form
      className={css.dialog}
      onSubmit={(e) => {
        e.preventDefault()
        if (choice?.allowed && readers) onChosen({ path: choice.path, access, local_only: readers === 'local' })
      }}
    >
      <h3>{t.security.choose}</h3>
      <Chooser path={null} onPath={setChoice} />
      {choice && !choice.allowed && <p className={page.muted}>{t.security.notThis}</p>}
      <h3>{t.security.rights}</h3>
      <Segmented
        label={t.security.rights}
        value={access}
        options={(Object.keys(t.security.accesses) as FolderAccess[]).map((value) => ({ value, label: t.security.accesses[value] }))}
        onChange={setAccess}
      />
      <h3>{t.security.readers}</h3>
      <Segmented
        label={t.security.readers}
        value={readers ?? ''}
        options={[
          { value: 'local', label: t.security.localModels },
          { value: 'every', label: t.security.everyModel },
        ]}
        onChange={(who) => setReaders(who === 'every' ? 'every' : 'local')}
      />
      {readers && <p className={page.muted}>{readers === 'every' ? t.security.everyHint : t.security.localHint}</p>}
      <div className={css.buttons}>
        <Button onClick={onClose}>{t.chat.cancel}</Button>
        <Button type="submit" icon="lock" disabled={!choice?.allowed || !readers}>
          {t.security.open}
        </Button>
      </div>
    </form>
  )
}

export function FolderDialog({
  open,
  onClose,
  onChosen,
}: {
  open: boolean
  onClose: () => void
  onChosen: (folder: NewFolder) => void
}) {
  const t = useT()
  return (
    <Dialog open={open} onClose={onClose} title={t.security.openFolder}>
      <Form onChosen={onChosen} onClose={onClose} />
    </Dialog>
  )
}
