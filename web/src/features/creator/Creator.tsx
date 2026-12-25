import { useLocation } from 'react-router'
import { errorText, useT } from '../../i18n'
import { creator } from '../../state/creator'
import page from '../page.module.css'
import { Page, Panel } from '../Page'
import { CharacterPanel } from './CharacterPanel'
import { CodePanel } from './code/Code'
import { Command } from './Command'
import { Journal } from './Journal'
import { Lock } from './Lock'
import { Mode } from './Mode'
import { Proposals } from './Proposals'
import { Rules } from './Rules'

/** Text for one of the fields, handed over by another place. It is not in the address, which is remembered. */
export interface Handed {
  say?: string
  /** What should be different in the program itself. */
  wish?: string
}

/** Who the assistant is and what it must always do. Everything can be read; changing it needs Creator Mode. */
export function CreatorPage() {
  const t = useT()
  const { value, failed } = creator.useLoaded()
  const { key, state } = useLocation()
  const on = value?.until != null
  return (
    <Page title={t.nav.creator} lead={t.creator.lead} wide>
      {failed && !value && <p role="alert">{errorText(t, failed)}</p>}
      {value && (
        <div className={page.beside}>
          <div className={page.stack}>
            <Mode until={value.until} />
            <Command key={key} on={on} first={(state as Handed | null)?.say ?? ''} />
            <Proposals />
            <CodePanel key={`code ${key}`} first={(state as Handed | null)?.wish ?? ''} />
            <Rules rules={value.rules} on={on} />
            <CharacterPanel character={value.character} on={on} />
          </div>
          <div className={page.stack}>
            <Journal on={on} />
            <Lock locked={value.locked} on={on} />
            <Panel title={t.creator.limits}>
              <ul className={`${page.list} ${page.solid}`}>
                {t.creator.limitList.map((limit) => (
                  <li key={limit}>{limit}</li>
                ))}
              </ul>
            </Panel>
          </div>
        </div>
      )}
    </Page>
  )
}
