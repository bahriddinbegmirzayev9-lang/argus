import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, type CommandPlan, type PlannedChange } from '../../api/client'
import { pathOf } from '../../app/destinations'
import { MAIN_FIELD_ID, say } from '../../app/ui'
import { Button, Check } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { asCreator } from '../../state/creator'
import { nextModel, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import { useAct } from '../../state/useAct'
import { during } from '../../state/work'
import page from '../page.module.css'
import { Panel } from '../Page'
import { MessageField } from '../talk/MessageField'
import type { Handed } from './Creator'
import css from './Creator.module.css'
import { FIELD_OF, valueText } from './values'

const LONGEST = 2000

/** What a change does, in the words of the page and not of the model. */
function Change({ change }: { change: PlannedChange }) {
  const t = useT()
  const f = useFormats()
  const { kind, before, after, final } = change
  const field = FIELD_OF[kind]
  const words = (value: string | null) => (field ? valueText(t, f, field, value) : value)
  // Turning a rule on or off does not change its words.
  const [from, to] = before === after ? [null, after] : [before, after]
  return (
    <>
      <strong>{t.creator.kinds[kind]}</strong>
      {from && <p className={css.before}>{words(from)}</p>}
      {(to !== null || field) && <p>{words(to)}</p>}
      {final && <small>{t.creator.final}</small>}
    </>
  )
}

function Preview({ plan, text, onDone }: { plan: CommandPlan; text: string; onDone: () => void }) {
  const t = useT()
  const navigate = useNavigate()
  const [left, setLeft] = useState<ReadonlySet<number>>(new Set())
  const { busy, failed, act } = useAct()
  const wanted = plan.changes.map((_, i) => i).filter((i) => !left.has(i))
  const place = plan.cannot === 'permissions' ? 'security' : plan.cannot === 'skills' ? 'skills' : null
  const carryOut = () =>
    act(async () => {
      const count = await asCreator(api.carryOut(plan.id, wanted))
      onDone()
      say(t.creator.done(count))
    })
  return (
    <div className={css.plan} role="group" aria-label={t.creator.plan}>
      {plan.cannot && (
        <p className={css.cannot} role="status">
          <Icon name={plan.cannot === 'security' ? 'security' : 'warning'} size={18} />
          <span>
            {t.creator.cannot[plan.cannot]} {place && <Link to={pathOf(place)}>{t.nav[place]}</Link>}
          </span>
        </p>
      )}
      {plan.changes.length > 0 && (
        <>
          <h3>{t.creator.plan}</h3>
          <ul>
            {plan.changes.map((change, i) => (
              <li key={i}>
                <Check
                  checked={!left.has(i)}
                  onChange={(take) => setLeft(new Set(take ? [...left].filter((n) => n !== i) : [...left, i]))}
                >
                  <Change change={change} />
                </Check>
              </li>
            ))}
          </ul>
        </>
      )}
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <div className={page.actions}>
        {plan.cannot === 'code' && (
          <Button onClick={() => void navigate(pathOf('creator'), { state: { wish: text } satisfies Handed })}>
            {t.code.asWish}
          </Button>
        )}
        {plan.changes.length > 0 && (
          <Button icon="check" disabled={busy || wanted.length === 0} onClick={() => void carryOut()}>
            {t.creator.carryOut(wanted.length)}
          </Button>
        )}
        <Button quiet onClick={onDone}>
          {plan.changes.length > 0 ? t.creator.discard : t.shell.close}
        </Button>
      </div>
    </div>
  )
}

/** Changing the assistant in plain words. A model only proposes; nothing happens before the user agrees. */
export function Command({ on, first }: { on: boolean; first: string }) {
  const t = useT()
  const [text, setText] = useState(first)
  const [plan, setPlan] = useState<CommandPlan | null>(null)
  const { busy, failed, act } = useAct()
  const models = useServer((s) => s.models)
  const chosen = useSettings((s) => s.model)
  const model = nextModel(models, chosen)
  const ready = on && !busy && text.trim() !== '' && model !== null
  const unable = models ? errorText(t, chosen ? 'model_missing' : 'no_models') : t.models.checking
  const submit = () => {
    if (!ready) return
    setPlan(null)
    void act(async () => setPlan(await during('thinking', api.plan(text.trim(), model.id))))
  }
  return (
    <Panel title={t.creator.command}>
      <div className={css.command}>
        <MessageField
          id={MAIN_FIELD_ID}
          aria-label={t.creator.command}
          placeholder={t.creator.commandPlaceholder}
          disabled={!on}
          maxLength={LONGEST}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onSubmit={submit}
        />
        <Button disabled={!ready} onClick={submit}>
          {t.creator.propose}
        </Button>
      </div>
      <p className={page.muted} role="status">
        {busy ? t.creator.proposing : model ? t.creator.commandHint(model.label) : unable}
      </p>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      {plan && (
        <Preview
          key={plan.id}
          plan={plan}
          text={text.trim()}
          onDone={() => {
            // The words stay after a refusal, so they can be put in another way.
            if (plan.changes.length > 0) setText('')
            setPlan(null)
          }}
        />
      )}
    </Panel>
  )
}
