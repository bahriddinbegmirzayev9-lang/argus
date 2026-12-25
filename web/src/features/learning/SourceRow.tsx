import { Link } from 'react-router'
import { api, codeOf, type Source, type Work } from '../../api/client'
import { say } from '../../app/ui'
import { Switch } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT, type Dictionary } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { sources } from '../../state/learning'
import { noteFailure } from '../../state/server'
import { Coverage } from './Coverage'
import { factsOf, hasLoss, KIND_ICONS, learnedOf } from './facts'
import css from './Learning.module.css'
import { sourcePath } from './places'
import { SourceMenu } from './SourceMenu'

/** What went wrong the last time, for something that was read before. */
export function troubleOf(t: Dictionary, { reading, study }: Source): string | null {
  if (reading.state === 'failed') return `${t.learning.notReadAgain} ${errorText(t, reading.error ?? 'internal')}`
  if (study?.state === 'failed') return `${t.learning.notStudied} ${errorText(t, study.error ?? 'internal')}`
  const error = study?.error ?? reading.error
  return error && error !== 'stopped' ? `${t.learning.partly} ${errorText(t, error)}` : null
}

export function UseSwitch({ source: { id, name, enabled } }: { source: Source }) {
  const t = useT()
  const change = (wanted: boolean) =>
    sources
      .alter(api.changeSource(id, { enabled: wanted }))
      .catch((error: unknown) => say(errorText(t, noteFailure(codeOf(error)))))
  return <Switch label={t.learning.inAnswers(name)} checked={enabled} onChange={(wanted) => void change(wanted)} />
}

export function SourceRow({ source, work }: { source: Source; work: Work | null }) {
  const t = useT()
  const f = useFormats()
  const trouble = work ? null : troubleOf(t, source)
  const facts = factsOf(t, f, source)
  return (
    <li className={css.row} data-source={source.id} data-off={!source.enabled || undefined}>
      <Icon name={KIND_ICONS[source.kind]} />
      <div>
        <Link to={sourcePath(source.id)}>{source.name}</Link>
        <small>{facts.join(', ')}</small>
        <Coverage source={source} work={work} />
        <small>{[hasLoss(source) && t.learning.readPartly, learnedOf(t, source)].filter(Boolean).join('. ')}</small>
        {trouble && <small className={css.trouble}>{trouble}</small>}
      </div>
      <UseSwitch source={source} />
      <SourceMenu source={source} />
    </li>
  )
}
