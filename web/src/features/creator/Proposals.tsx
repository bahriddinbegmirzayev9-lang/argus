import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, type Observation, type Proposal } from '../../api/client'
import { say } from '../../app/ui'
import { NEW, writeDraft } from '../../chat/drafts'
import { open } from '../../chat/talk'
import { Button, TextBox } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { code } from '../../state/code'
import { proposals } from '../../state/proposals'
import { nextModel, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import { useAct } from '../../state/useAct'
import { during } from '../../state/work'
import page from '../page.module.css'
import { Panel } from '../Page'
import css from './Proposals.module.css'
import { useCreatorAct } from './useCreatorAct'

/** The longest rule. A proposal is as long at most. */
const LONGEST = 500

/** What has happened again and again, in a sentence. */
function StoodOut({ seen }: { seen: Observation }) {
  const t = useT()
  const f = useFormats()
  const { kind, tool, error, skill, times } = seen
  const step = tool ? t.steps.names[tool] : ''
  const sentence = {
    failed: () => t.proposals.seen.failed(step, times),
    refused: () => t.proposals.seen.refused(step, times),
    skill: () => t.proposals.seen.skill(skill ?? '', times),
    absent: () => t.proposals.seen.absent(times),
  }[kind]()
  return (
    <>
      <h3>{sentence}</h3>
      <p>
        {error && kind === 'failed' && <>{errorText(t, error)} </>}
        <small>{t.proposals.last(f.moment(seen.last_at))}</small>
      </p>
    </>
  )
}

function Cases({ seen }: { seen: Observation }) {
  const t = useT()
  // The same conversation can come more than once.
  const places = [...new Map(seen.cases.map(({ conversation }) => [conversation.id, conversation])).values()]
  if (places.length === 0) return null
  return (
    <p className={css.cases}>
      {t.proposals.cases}:{' '}
      {places.map(({ id, title }, i) => (
        <span key={id}>
          {i > 0 && ', '}
          <Link className={page.link} to={`/c/${id}`}>
            {title}
          </Link>
        </span>
      ))}
    </p>
  )
}

function useModel() {
  const models = useServer((s) => s.models)
  const chosen = useSettings((s) => s.model)
  return nextModel(models, chosen)
}

/** Something that has stood out. A model is asked only when the user wants that. */
function Seen({ seen, onNothing }: { seen: Observation; onNothing: (answer: Proposal) => void }) {
  const t = useT()
  const language = useSettings((s) => s.language)
  const model = useModel()
  const { busy, failed, act } = useAct()
  const ask = () =>
    act(async () => {
      const answer = await proposals.alter(during('thinking', api.propose(seen.id, model?.id ?? null, language)))
      if (answer.kind === 'nothing') onNothing(answer)
    })
  return (
    <>
      <StoodOut seen={seen} />
      <Cases seen={seen} />
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <div className={css.actions}>
        <Button disabled={busy || !model} onClick={() => void ask()}>
          {busy ? t.proposals.asking : t.proposals.ask}
        </Button>
        <Button quiet disabled={busy} onClick={() => void act(() => proposals.alter(api.settle(seen.id)))}>
          {t.proposals.leave}
        </Button>
      </div>
    </>
  )
}

/** What the assistant would change. It can be put in other words first, and nothing happens without a yes. */
function Offer({ proposal }: { proposal: Proposal }) {
  const t = useT()
  const navigate = useNavigate()
  const model = useModel()
  const [text, setText] = useState(proposal.text)
  const { busy, failed, act, change, mode } = useCreatorAct(t.proposals.mode)
  const kind = proposal.kind === 'nothing' ? 'rule' : proposal.kind
  const words = text.trim()
  const accept = () =>
    change(async () => {
      if (kind === 'code') {
        // First what can fail, so that the proposal is still there then.
        const conversation = await code.alter(api.beginChange(words, model?.id ?? null))
        await proposals.alter(api.acceptProposal(proposal.id, words))
        await navigate(`/c/${conversation.id}`)
        return
      }
      await proposals.alter(api.acceptProposal(proposal.id, words))
      if (kind === 'rule') return say(t.proposals.added)
      writeDraft(NEW, t.proposals.skillText(words))
      await open(null)
      await navigate('/')
    })
  return (
    <>
      <StoodOut seen={proposal.observation} />
      <h4>{t.proposals.kinds[kind]}</h4>
      <TextBox
        sentence
        aria-label={t.proposals.text}
        maxLength={LONGEST}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <p>{proposal.reason}</p>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <div className={css.actions}>
        <Button icon="check" disabled={busy || !words} onClick={accept}>
          {t.proposals.accept[kind]}
        </Button>
        <Button quiet disabled={busy} onClick={() => void act(() => proposals.alter(api.declineProposal(proposal.id)))}>
          {t.proposals.refuse}
        </Button>
      </div>
      {mode}
    </>
  )
}

/** What has stood out in the work of the last weeks, and what the assistant would change because of it. */
export function Proposals() {
  const t = useT()
  const { value, failed } = proposals.useLoaded()
  const [nothing, setNothing] = useState<Proposal | null>(null)
  const calm = value !== null && value.observations.length + value.proposals.length === 0 && !nothing
  return (
    <Panel title={t.proposals.title}>
      <p className={page.muted}>{t.proposals.lead}</p>
      {failed && !value && <p className={page.failed}>{errorText(t, failed)}</p>}
      {calm && <p className={css.none}>{t.proposals.none}</p>}
      <ul className={css.list}>
        {nothing && (
          <li data-settled>
            <StoodOut seen={nothing.observation} />
            <p role="status">
              {t.proposals.nothing} {nothing.reason}
            </p>
            <div className={css.actions}>
              <Button quiet onClick={() => setNothing(null)}>
                {t.shell.close}
              </Button>
            </div>
          </li>
        )}
        {value?.proposals.map((proposal) => (
          <li key={proposal.id}>
            <Offer proposal={proposal} />
          </li>
        ))}
        {value?.observations.map((seen) => (
          <li key={seen.id}>
            <Seen seen={seen} onNothing={setNothing} />
          </li>
        ))}
      </ul>
    </Panel>
  )
}
