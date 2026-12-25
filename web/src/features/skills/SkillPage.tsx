import { useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import {
  api, type PastStep, type Skill, type SkillDifference, type SkillInput, type SkillVersion,
} from '../../api/client'
import { pathOf } from '../../app/destinations'
import { say } from '../../app/ui'
import { Confirm } from '../../design/Confirm'
import { Button } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { Station, Stations } from '../../design/Stations'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { CodeBlock } from '../../markdown/CodeBlock'
import { Markdown } from '../../markdown/Markdown'
import { creator } from '../../state/creator'
import { useServer } from '../../state/server'
import { skills, waits } from '../../state/skills'
import { useRead } from '../../state/useRead'
import { during } from '../../state/work'
import { useCreatorAct } from '../creator/useCreatorAct'
import source from '../learning/Source.module.css'
import { useWorker } from '../learning/Steps'
import page from '../page.module.css'
import { Panel } from '../Page'
import approval from '../talk/Approval.module.css'
import { Elapsed } from '../talk/Elapsed'
import { shown } from '../talk/visible'
import { asFile, readGiven } from './given'
import { editPath, skillPath } from './paths'
import css from './Skills.module.css'

/** What is different from the version in use, or from the one before. */
function Changes({ skill, version, since }: { skill: Skill; version: SkillVersion; since: number }) {
  const t = useT()
  const { value, failed } = useRead<SkillDifference[]>(
    (signal) => api.skillChanges(skill.id, version.number, since, signal),
    `${skill.id} ${version.number} ${version.made_at} ${since}`,
  )
  if (failed) return <p className={page.failed}>{errorText(t, failed)}</p>
  if (!value) return null
  return (
    <Panel title={t.skills.changes(since)}>
      {value.length === 0 && <p className={page.muted}>{t.skills.same}</p>}
      <div className={css.changes}>
        {value.map(({ field, lines, hidden }) => (
          <section key={field}>
            <h3>{t.skills.fields[field]}</h3>
            <pre className={approval.lines} tabIndex={0} aria-label={t.skills.fields[field]}>
              {lines.map((line, i) => (
                <span key={i} data-kind={line.kind}>
                  {{ same: '  ', gone: '− ', new: '+ ' }[line.kind]}
                  {shown(line.text)}
                  {'\n'}
                </span>
              ))}
            </pre>
            {hidden > 0 && <p className={page.muted}>{t.approval.hidden(hidden)}</p>}
          </section>
        ))}
      </div>
    </Panel>
  )
}

function GivenTo({ text, inputs }: { text: string; inputs: readonly SkillInput[] }) {
  const t = useT()
  const given = readGiven(text)
  if (!given) return <pre className={css.text}>{shown(text)}</pre>
  return (
    <dl className={css.given}>
      {Object.entries(given).map(([name, value]) => {
        const isFile = inputs.some((one) => one.name === name && one.kind === 'file')
        const file = asFile(value)
        return (
          <div key={name}>
            <dt className="reading">{name}</dt>
            <dd>
              {isFile ? (
                <>
                  {file.name}
                  <pre className={css.text}>{shown(file.text)}</pre>
                </>
              ) : typeof value === 'boolean' ? (
                value ? t.creator.yes : t.creator.no
              ) : (
                shown(typeof value === 'string' ? value : JSON.stringify(value))
              )}
            </dd>
          </div>
        )
      })}
    </dl>
  )
}

/** Each test with what came of it. */
function Tests({ version }: { version: SkillVersion }) {
  const t = useT()
  const guide = version.program === null
  if (version.tests.length === 0) return <p className={page.muted}>{t.skills.noTests}</p>
  return (
    <ol className={css.tests}>
      {version.tests.map((test, i) => {
        const result = version.results[i]
        const outcome = result ? (result.passed ? 'passed' : 'failed') : 'none'
        return (
          <li key={i} data-outcome={outcome}>
            <h3>
              {t.skills.form.test(i + 1)} <small>{t.skills.outcome[outcome]}</small>
            </h3>
            <h4>{guide ? t.skills.asked : t.skills.given}</h4>
            {guide ? <p>{shown(test.given)}</p> : <GivenTo text={test.given} inputs={version.inputs} />}
            <h4>{t.skills.expected}</h4>
            {guide ? <p>{shown(test.expect)}</p> : <pre className={css.text}>{shown(test.expect)}</pre>}
            {result && (
              <>
                <h4>{t.skills.got}</h4>
                {result.got && guide ? (
                  <div className={css.answer} tabIndex={0} role="group" aria-label={t.skills.got}>
                    <Markdown text={result.got} />
                  </div>
                ) : (
                  <pre className={css.text} tabIndex={0}>
                    {shown(result.got)}
                  </pre>
                )}
                {result.why && <p className={result.passed ? page.muted : page.failed}>{shown(result.why)}</p>}
                {result.model && <small>{result.model}</small>}
              </>
            )}
          </li>
        )
      })}
    </ol>
  )
}

function Access({ version }: { version: SkillVersion }) {
  const t = useT()
  const { rights } = t.skills
  const program = version.program !== null
  const files = version.inputs.some((input) => input.kind === 'file')
  const items = [
    version.local_only ? rights.local : rights.every,
    !program && rights.guide,
    program && (files ? rights.files : rights.noFiles),
    program && rights.apart,
    program && (version.makes_files ? rights.keeps : rights.drops),
    version.needs.length > version.missing.length &&
      rights.needs(version.needs.filter((name) => !version.missing.includes(name)).join(', ')),
  ]
  return (
    <Panel title={t.skills.access}>
      <ul className={`${page.list} ${page.solid}`}>
        {items.filter(Boolean).map((item) => (
          <li key={String(item)}>{item}</li>
        ))}
      </ul>
      {version.missing.length > 0 && <p className={page.failed}>{rights.missing(version.missing.join(', '))}</p>}
    </Panel>
  )
}

function Versions({ skill, version, onChoose }: { skill: Skill; version: SkillVersion; onChoose: () => void }) {
  const t = useT()
  const f = useFormats()
  return (
    <Panel title={t.skills.versions}>
      <ol className={css.versions}>
        {skill.versions.map((one) => (
          <li key={one.number} data-on={one.number === skill.active || undefined}>
            <Link
              to={skillPath(skill.id, one.number)}
              replace
              aria-current={one === version ? 'true' : undefined}
              onClick={onChoose}
            >
              {t.skills.version(one.number)}
            </Link>
            <small>
              {[
                one.number === skill.active && t.skills.stations.on.toLocaleLowerCase(),
                t.skills.by[one.author],
                f.moment(one.made_at),
              ]
                .filter(Boolean)
                .join(', ')}
            </small>
          </li>
        ))}
      </ol>
    </Panel>
  )
}

/** Where and when it was used, the latest first. */
function Uses({ skill }: { skill: Skill }) {
  const t = useT()
  const f = useFormats()
  const { value } = useRead<PastStep[]>(
    async (signal) => (await api.skillUses(skill.id, null, signal)).steps,
    `${skill.id} ${skill.used} ${skill.last_used_at}`,
  )
  if (skill.used === 0) return null
  return (
    <Panel title={t.skills.uses}>
      <p className={page.muted}>{t.skills.used(skill.used)}</p>
      <ul className={css.uses}>
        {value?.map(({ step, conversation }) => (
          <li key={step.id} data-failed={step.status !== 'done' || undefined}>
            <Link to={`/c/${conversation.id}`}>{conversation.title}</Link>
            <small>{[f.moment(step.began_at), step.status !== 'done' && t.steps.status[step.status]].filter(Boolean).join(', ')}</small>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function Opened({ skill }: { skill: Skill }) {
  const t = useT()
  const f = useFormats()
  const navigate = useNavigate()
  const [search] = useSearchParams()
  const { busy, failed, act, change, mode } = useCreatorAct(t.skills.mode)
  const [testingSince, setTestingSince] = useState<number | null>(null)
  const [asking, setAsking] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)

  const [newest, ...older] = skill.versions as [SkillVersion, ...SkillVersion[]]
  const version = skill.versions.find((one) => one.number === Number(search.get('v'))) ?? newest
  const isOn = version.number === skill.active
  const proposed = version === newest && waits(skill)
  const draft = version === newest && !version.was_on
  const before = skill.versions.find((one) => one.number < version.number)
  const since = isOn ? null : (skill.active ?? before?.number ?? null)
  const worker = useWorker(version.local_only)
  const known = useServer((s) => s.models !== null)
  const guide = version.program === null

  const test = () =>
    change(async () => {
      setTestingSince(Date.now())
      try {
        const work = skills.alter(api.testSkill(skill.id, version.number, guide ? (worker?.id ?? null) : null))
        await (guide ? during('thinking', work) : work)
      } finally {
        setTestingSince(null)
      }
    })
  const turnOn = () =>
    change(async () => {
      await skills.alter(api.turnSkillOn(skill.id, version))
    })
  const drop = () =>
    change(async () => {
      const left = await skills.alter(api.dropDraft(skill.id))
      await navigate(left ? skillPath(skill.id) : pathOf('skills'), { replace: true })
    })
  const written = [t.skills.version(version.number), t.skills.by[version.author], f.moment(version.made_at)]
  const fine = version.results.filter((result) => result.passed).length
  const note = (text: ReactNode) => text && <small>{text}</small>
  return (
    <>
      <header className={source.head}>
        <Link to={pathOf('skills')}>
          <Icon name="chevron" size={16} />
          {t.skills.back}
        </Link>
        <div>
          <Icon name="skills" />
          <h1 ref={heading} tabIndex={-1}>
            {version.name}
          </h1>
        </div>
        <p className={css.purpose}>{version.purpose}</p>
      </header>

      {proposed && (
        <section className={`${css.proposal} glass`}>
          <h2>{skill.versions.length > 1 ? t.skills.proposedChange : t.skills.proposal}</h2>
          <p>{version.reason}</p>
          {version.conversation && (
            <Link className={page.link} to={`/c/${version.conversation.id}`}>
              {version.conversation.title}
            </Link>
          )}
          {version.influenced && (
            <p className={css.warning}>
              <Icon name="warning" size={17} />
              {t.skills.influenced}
            </p>
          )}
        </section>
      )}

      <Stations>
        <Station name={t.skills.stations.written} state={written.join(', ')} done>
          <div className={page.actions}>
            <Button icon="edit" onClick={() => void navigate(editPath(skill.id, version.number))}>
              {t.chat.edit}
            </Button>
            {draft && (
              <Button quiet disabled={busy} onClick={drop}>
                {proposed ? t.skills.refuse : t.skills.drop}
              </Button>
            )}
          </div>
        </Station>
        <Station
          name={t.skills.stations.tested}
          done={version.passed}
          state={testingSince === null ? (version.results.length > 0 ? t.skills.passed(fine, version.results.length) : t.skills.notYet) : t.skills.testing}
        >
          {testingSince === null ? (
            <Button icon="test" disabled={busy || version.tests.length === 0 || (guide && !worker)} onClick={test}>
              {t.skills.test}
            </Button>
          ) : (
            <p className="reading">
              <Elapsed since={testingSince} />
            </p>
          )}
          {note(
            version.tests.length === 0
              ? t.skills.needsTests
              : !guide
                ? t.skills.testedApart
                : worker
                  ? t.skills.testedBy(worker.label)
                  : known && t.errors.no_models,
          )}
        </Station>
        <Station
          name={t.skills.stations.on}
          done={isOn}
          state={isOn ? t.skills.nowOn : skill.active !== null ? t.skills.otherOn(skill.active) : t.skills.notYet}
        >
          {isOn ? (
            <Button disabled={busy} onClick={() => void act(() => skills.alter(api.turnSkillOff(skill.id)))}>
              {t.skills.turnOff}
            </Button>
          ) : (
            <Button icon="check" disabled={busy || !version.passed} onClick={turnOn}>
              {version.was_on && skill.active !== null ? t.skills.goBack : t.skills.turnOn}
            </Button>
          )}
          {!isOn && !version.passed && note(t.skills.needsPass)}
        </Station>
      </Stations>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}

      <div className={page.beside}>
        <div className={page.stack}>
          {since !== null && <Changes skill={skill} version={version} since={since} />}
          {version.guide && (
            <Panel title={t.skills.guide}>
              <Markdown text={version.guide} />
            </Panel>
          )}
          {version.program !== null && (
            <Panel title={t.skills.program}>
              {version.inputs.length > 0 && (
                <dl className={css.given}>
                  {version.inputs.map((input) => (
                    <div key={input.name}>
                      <dt className="reading">{input.name}</dt>
                      <dd>
                        {input.about} <small>{[t.skills.form.inputKinds[input.kind], input.required && t.skills.form.required].filter(Boolean).join(', ')}</small>
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
              <div className={css.source}>
                <CodeBlock code={shown(version.program)} language="python" writing={false} />
              </div>
            </Panel>
          )}
          <Panel title={t.skills.tests}>
            <Tests version={version} />
          </Panel>
        </div>
        <div className={page.stack}>
          <Access version={version} />
          {older.length > 0 && (
            <Versions
              skill={skill}
              version={version}
              // What can be done with a version stands at the top, and on narrow screens that is far away.
              onChoose={() => {
                heading.current?.focus({ preventScroll: true })
                heading.current?.scrollIntoView({ block: 'center' })
              }}
            />
          )}
          <Uses skill={skill} />
          <div>
            <Button quiet icon="trash" disabled={busy} onClick={() => change(() => Promise.resolve(setAsking(true)))}>
              {t.skills.remove}
            </Button>
          </div>
        </div>
      </div>
      <Confirm
        open={asking}
        title={t.skills.removeTitle}
        action={t.skills.remove}
        onClose={() => setAsking(false)}
        onConfirm={async () => {
          await api.removeSkill(skill.id)
          say(t.skills.removed)
          await navigate(pathOf('skills'), { replace: true })
          await skills.load()
        }}
      >
        <p>{t.skills.removeText}</p>
      </Confirm>
      {mode}
    </>
  )
}

/** One skill: how far it has come, what is in it, and what it may do. */
export function SkillPage() {
  const t = useT()
  const { id = '' } = useParams()
  creator.useLoaded()
  const { value: all, failed } = skills.useLoaded()
  const skill = all?.find((one) => one.id === id)
  return (
    <div className={page.scroll}>
      <div className={page.page} data-wide>
        {skill ? (
          <Opened key={id} skill={skill} />
        ) : (
          (all ?? failed) && (
            <header className={source.head}>
              <Link to={pathOf('skills')}>
                <Icon name="chevron" size={16} />
                {t.skills.back}
              </Link>
              <h1 tabIndex={-1}>{errorText(t, failed ?? 'not_found')}</h1>
            </header>
          )
        )}
      </div>
    </div>
  )
}
