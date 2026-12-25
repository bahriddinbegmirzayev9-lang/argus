import { useId } from 'react'
import { useNavigate } from 'react-router'
import { codeOf } from '../../api/client'
import { say } from '../../app/ui'
import { NEW, setWithoutMemory, useDraft } from '../../chat/drafts'
import { changeConversation } from '../../chat/library'
import { useTalk } from '../../chat/talk'
import { Button, Popover, Switch } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { memories } from '../../state/memories'
import { noteFailure } from '../../state/server'
import css from './Composer.module.css'
import picker from './ModelPicker.module.css'

/** Whether this conversation uses and adds to what is remembered about the user. */
export function MemorySwitch({ place }: { place: string }) {
  const t = useT()
  const navigate = useNavigate()
  const name = useId()
  const withoutMemory = useDraft(place).withoutMemory ?? false
  const usesMemory = useTalk((s) => s.conversation?.uses_memory ?? true)
  const offEverywhere = memories.use((s) => s.value?.policy.use === false)
  const on = place === NEW ? !withoutMemory : usesMemory
  const change = (wanted: boolean) => {
    if (place === NEW) setWithoutMemory(place, !wanted)
    else changeConversation(place, { uses_memory: wanted }).catch((error: unknown) => say(errorText(t, noteFailure(codeOf(error)))))
  }
  const title = `${t.recall.switch}: ${on ? t.recall.on : t.recall.off}`
  return (
    <Popover
      label={t.recall.switch}
      button={(opens) => (
        <button
          type="button"
          className={picker.button}
          aria-label={title}
          title={title}
          onClick={() => void memories.load()}
          {...opens}
        >
          <Icon name={on ? 'memory' : 'memoryOff'} size={18} />
          {!on && <small>{t.recall.offHere}</small>}
        </button>
      )}
    >
      {(close) => (
        <div className={css.memory}>
          <div>
            <strong id={name}>{t.recall.switch}</strong>
            <Switch labelledBy={name} checked={on} onChange={change} />
          </div>
          <p>{t.recall.switchHint}</p>
          {offEverywhere && <p role="status">{t.recall.offEverywhere}</p>}
          <Button
            quiet
            icon="memory"
            onClick={() => {
              close()
              void navigate('/memory')
            }}
          >
            {t.recall.manage}
          </Button>
        </div>
      )}
    </Popover>
  )
}
