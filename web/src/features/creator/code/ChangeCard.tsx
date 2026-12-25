import { Link } from 'react-router'
import { Icon } from '../../../design/Icon'
import { useT } from '../../../i18n'
import { code, wayOf } from '../../../state/code'
import skills from '../../skills/Skills.module.css'
import { changePath } from './paths'

/** Below an answer about the program itself: what has come of it. The decision is made on a page of its own. */
export function ChangeCard({ id }: { id: string }) {
  const t = useT()
  const { value } = code.useLoaded()
  const change = value?.changes.find((one) => one.id === id)
  if (!change) return null
  const installed = change.status === 'installed' && change.version !== null
  const about = [
    installed ? t.code.page.installed(change.version ?? 0) : t.code.states[wayOf(change)],
    change.files.length > 0 && t.code.files(change.files.length),
  ]
  return (
    <ul className={skills.offers}>
      <li>
        <Icon name="creator" />
        <div>
          <strong>{t.code.card}</strong>
          <small>{about.filter(Boolean).join(', ')}</small>
        </div>
        <Link className={skills.review} to={changePath(id)}>
          {t.code.look}
        </Link>
      </li>
    </ul>
  )
}
