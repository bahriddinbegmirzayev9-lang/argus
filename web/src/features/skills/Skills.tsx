import { Link, useNavigate } from 'react-router'
import { api, type Skill } from '../../api/client'
import { NEW, writeDraft } from '../../chat/drafts'
import { open } from '../../chat/talk'
import { Button, Switch } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { creator } from '../../state/creator'
import { activeOf, newestOf, skills, waits } from '../../state/skills'
import { useCreatorAct } from '../creator/useCreatorAct'
import page from '../page.module.css'
import { Page, Panel } from '../Page'
import { EXAMPLES } from './examples'
import { NEW_SKILL, skillPath } from './paths'
import css from './Skills.module.css'

/** How far it has come: written, tested, in use. The same three stations as on its own page. */
function Way({ tested, on }: { tested: boolean; on: boolean }) {
  return (
    <span className={css.way} aria-hidden="true">
      <i data-done />
      <i data-done={tested || undefined} />
      <i data-done={on || undefined} />
    </span>
  )
}

function Row({ skill, busy, onSwitch }: { skill: Skill; busy: boolean; onSwitch: (skill: Skill, on: boolean) => void }) {
  const t = useT()
  const f = useFormats()
  const newest = newestOf(skill)
  const active = activeOf(skill)
  const proposed = waits(skill)
  const shown = active ?? newest
  const facts = [
    t.skills.kinds[shown.program === null ? 'guide' : 'program'],
    active
      ? t.skills.used(skill.used)
      : newest.results.length > 0
        ? t.skills.passed(newest.results.filter((result) => result.passed).length, newest.results.length)
        : t.skills.outcome.none,
    skill.failed > 0 && t.skills.failures(skill.failed),
    skill.last_used_at !== null && f.moment(skill.last_used_at),
  ]
  return (
    <li className={css.row}>
      <Way tested={newest.passed} on={active !== undefined} />
      <div>
        <Link to={skillPath(skill.id)}>{shown.name}</Link>
        <p>{shown.purpose}</p>
        <small>{facts.filter(Boolean).join(', ')}</small>
      </div>
      {proposed ? (
        <Link className={css.review} to={skillPath(skill.id)}>
          {t.skills.review}
        </Link>
      ) : (
        <Switch
          label={t.skills.use(shown.name)}
          checked={active !== undefined}
          disabled={busy || (!active && !newest.passed)}
          onChange={(on) => onSwitch(skill, on)}
        />
      )}
    </li>
  )
}

/** Everything that Argus does in a set way. */
export function SkillsPage() {
  const t = useT()
  const navigate = useNavigate()
  creator.useLoaded()
  const { value: all, failed: notLoaded } = skills.useLoaded()
  const { busy, failed, act, change, mode } = useCreatorAct(t.skills.mode)
  const groups = {
    waiting: all?.filter(waits) ?? [],
    on: all?.filter((skill) => !waits(skill) && skill.active !== null) ?? [],
    off: all?.filter((skill) => !waits(skill) && skill.active === null) ?? [],
  }
  const onSwitch = (skill: Skill, on: boolean) => {
    if (on) change(() => skills.alter(api.turnSkillOn(skill.id, newestOf(skill))))
    else void act(() => skills.alter(api.turnSkillOff(skill.id)))
  }
  const askForOne = async () => {
    writeDraft(NEW, t.skills.askText)
    await open(null)
    await navigate('/')
  }
  const trouble = failed ?? notLoaded
  return (
    <Page title={t.nav.skills} lead={t.skills.lead}>
      <div className={page.actions}>
        <Button icon="plus" onClick={() => void navigate(NEW_SKILL)}>
          {t.skills.create}
        </Button>
        <Button quiet icon="conversations" onClick={() => void askForOne()}>
          {t.skills.ask}
        </Button>
      </div>
      {trouble && (
        <p role="alert" className={page.failed}>
          {errorText(t, trouble)}
        </p>
      )}
      {(['waiting', 'on', 'off'] as const).map(
        (name) =>
          groups[name].length > 0 && (
            <Panel key={name} title={t.skills.groups[name]}>
              <ul className={css.rows} data-group={name}>
                {groups[name].map((skill) => (
                  <Row key={skill.id} skill={skill} busy={busy} onSwitch={onSwitch} />
                ))}
              </ul>
            </Panel>
          ),
      )}
      {all?.length === 0 && (
        <Panel title={t.skills.none}>
          <p className={css.none}>{t.skills.noneHint}</p>
          <h3 className={css.begin}>{t.skills.begin}</h3>
          <ul className={css.examples}>
            {EXAMPLES.map((which) => (
              <li key={which}>
                <Link to={`${NEW_SKILL}?from=${which}`}>
                  <strong>{t.skills.examples[which].name}</strong>
                  <span>{t.skills.examples[which].purpose}</span>
                  <small>{t.skills.kinds[which === 'column' ? 'program' : 'guide']}</small>
                </Link>
              </li>
            ))}
          </ul>
        </Panel>
      )}
      {mode}
    </Page>
  )
}
