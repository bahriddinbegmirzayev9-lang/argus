import { useId, useState, type ReactNode } from 'react'
import { api, type Character } from '../../api/client'
import { Button, Chosen, TextBox, TextField } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { asCreator } from '../../state/creator'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { Panel } from '../Page'
import css from './Creator.module.css'

const LONGEST_ADDRESS = 60
const LONGEST_INSTRUCTIONS = 4000

/** The parts that are written, saved together once they are right. */
function Written({ character, on, onSave }: { character: Character; on: boolean; onSave: (wanted: Partial<Character>) => void }) {
  const t = useT()
  const id = useId()
  const before = { address: character.address, instructions: character.instructions }
  const [now, setNow] = useState(before)
  const changed = now.address.trim() !== before.address || now.instructions.trim() !== before.instructions
  return (
    <form
      className={css.written}
      onSubmit={(e) => {
        e.preventDefault()
        onSave({ address: now.address.trim(), instructions: now.instructions.trim() })
      }}
    >
      <label htmlFor={`${id}-address`}>{t.creator.address}</label>
      <TextField
        id={`${id}-address`}
        disabled={!on}
        maxLength={LONGEST_ADDRESS}
        placeholder={t.creator.addressPlaceholder}
        value={now.address}
        onChange={(e) => setNow({ ...now, address: e.target.value })}
      />
      <label htmlFor={`${id}-instructions`}>{t.creator.instructions}</label>
      <TextBox
        id={`${id}-instructions`}
        rows={3}
        disabled={!on}
        maxLength={LONGEST_INSTRUCTIONS}
        placeholder={t.creator.instructionsPlaceholder}
        value={now.instructions}
        onChange={(e) => setNow({ ...now, instructions: e.target.value })}
      />
      {on && changed && (
        <div className={page.actions}>
          <Button type="submit" icon="check">
            {t.history.save}
          </Button>
          <Button quiet onClick={() => setNow(before)}>
            {t.chat.cancel}
          </Button>
        </div>
      )}
    </form>
  )
}

/** How the assistant speaks. Unlike a rule, this gives way to what is asked for in a conversation. */
export function CharacterPanel({ character, on }: { character: Character; on: boolean }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const change = (wanted: Partial<Character>) => void act(() => asCreator(api.setCharacter({ ...character, ...wanted })))
  const row = (name: string, choice: ReactNode, hint?: string) => (
    <div className={page.row}>
      <div>
        <h3>{name}</h3>
        {hint && <p className={page.muted}>{hint}</p>}
      </div>
      {choice}
    </div>
  )
  return (
    <Panel title={t.creator.character}>
      <p className={page.muted}>{t.creator.characterHint}</p>
      <div className={css.character}>
        {row(
          t.creator.tone,
          <Chosen label={t.creator.tone} value={character.tone} names={t.creator.tones} disabled={!on || busy} onChange={(tone) => change({ tone })} />,
        )}
        {row(
          t.creator.length,
          <Chosen label={t.creator.length} value={character.length} names={t.creator.lengths} disabled={!on || busy} onChange={(length) => change({ length })} />,
        )}
        {row(
          t.creator.language,
          <Chosen label={t.creator.language} value={character.language} names={t.creator.languages} disabled={!on || busy} onChange={(language) => change({ language })} />,
        )}
        {row(
          t.creator.manner,
          <Chosen label={t.creator.manner} value={character.manner} names={t.creator.manners} disabled={!on || busy} onChange={(manner) => change({ manner })} />,
          t.creator.mannerHint,
        )}
      </div>
      <Written key={`${character.address}\n${character.instructions}`} character={character} on={on} onSave={change} />
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </Panel>
  )
}
