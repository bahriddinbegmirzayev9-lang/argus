import { useTalk } from '../../chat/talk'
import { detailText, useT } from '../../i18n'
import { useAssistant } from '../../state/assistant'
import { Elapsed } from './Elapsed'
import css from './Talk.module.css'

/** What the assistant is doing, below the core that shows it. */
export function Presence() {
  const t = useT()
  const { state, detail, since } = useAssistant()
  const began = useTalk((s) => (s.live ? s.conversation?.messages.at(-1)?.created_at : undefined))
  return (
    <div className={css.presence}>
      {state !== 'idle' && (
        <>
          <strong>{t.states[state]}</strong>
          {state !== 'error' && <span className="reading"><Elapsed since={began ?? since} /></span>}
          {/* Failed answers say why in their own place. */}
          {detail && !(detail in t.errors) && <p>{detailText(t, detail)}</p>}
        </>
      )}
    </div>
  )
}
