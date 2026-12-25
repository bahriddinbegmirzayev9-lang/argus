import { Link } from 'react-router'
import { refreshActivity } from '../../chat/activity'
import { useT } from '../../i18n'
import { useWaiting, waiting } from '../../state/waiting'
import page from '../page.module.css'
import { Panel } from '../Page'
import { Approval } from '../talk/Approval'

/** Questions that wait for the user in any conversation. They can be answered here too. */
export function Asked() {
  const t = useT()
  const { value } = useWaiting()
  if (!value || value.length === 0) return null
  return (
    <Panel title={t.security.waiting}>
      {value.map(({ step, conversation }) => (
        <div key={step.id}>
          <Link className={page.link} to={`/c/${conversation.id}`}>
            {conversation.title}
          </Link>
          <Approval
            step={step}
            onDecided={() => {
              void waiting.load()
              void refreshActivity()
            }}
          />
        </div>
      ))}
    </Panel>
  )
}
