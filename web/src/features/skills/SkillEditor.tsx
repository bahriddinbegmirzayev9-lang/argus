import { useId, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { api, type Skill, type SkillInput, type SkillText } from '../../api/client'
import { pathOf } from '../../app/destinations'
import { say } from '../../app/ui'
import { Button, Check, Chosen, IconButton, Segmented, Select, Switch, TextBox, TextField } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { creator } from '../../state/creator'
import { newestOf, skills } from '../../state/skills'
import source from '../learning/Source.module.css'
import { useCreatorAct } from '../creator/useCreatorAct'
import page from '../page.module.css'
import { Panel } from '../Page'
import { draftFrom, EMPTY_TEST, isInputName, isReady, keepDraft, textFrom, useSkillDrafts, type Kind, type SkillDraft } from './drafts'
import { EMPTY, EXAMPLES, exampleText, type Example } from './examples'
import { asFile, programFor, readGiven, writeGiven, type Given } from './given'
import { skillPath } from './paths'
import css from './Skills.module.css'

const MOST_INPUTS = 10
const MOST_TESTS = 10

/** A name, what belongs to it, and a word of explanation. */
function Field({ name, hint, children }: { name: string; hint?: string; children: (id: string) => ReactNode }) {
  const id = useId()
  return (
    <div className={css.field}>
      <label htmlFor={id}>{name}</label>
      {hint && <p className={page.muted}>{hint}</p>}
      {children(id)}
    </div>
  )
}

function Inputs({ inputs, onChange }: { inputs: SkillInput[]; onChange: (inputs: SkillInput[], renamed?: [string, string]) => void }) {
  const t = useT()
  const { form } = t.skills
  const put = (i: number, wanted: Partial<SkillInput>) => {
    const next = inputs.map((input, at) => (at === i ? { ...input, ...wanted } : input))
    onChange(next, wanted.name === undefined ? undefined : [inputs[i]!.name, wanted.name])
  }
  return (
    <>
      <ul className={css.inputs}>
        {inputs.map((input, i) => (
          <li key={i}>
            <TextField
              className="reading"
              aria-label={form.inputName}
              placeholder={form.inputName}
              aria-invalid={(input.name !== '' && !isInputName(input.name)) || undefined}
              maxLength={31}
              value={input.name}
              onChange={(e) => put(i, { name: e.target.value })}
            />
            <Chosen label={form.inputKind} value={input.kind} names={form.inputKinds} onChange={(kind) => put(i, { kind })} />
            <TextField
              aria-label={form.inputAbout}
              placeholder={form.inputAbout}
              maxLength={200}
              value={input.about}
              onChange={(e) => put(i, { about: e.target.value })}
            />
            <Check checked={input.required} onChange={(required) => put(i, { required })}>
              {form.required}
            </Check>
            <IconButton icon="trash" label={`${form.drop}: ${input.name}`} onClick={() => onChange(inputs.filter((_, at) => at !== i))} />
          </li>
        ))}
      </ul>
      {inputs.length < MOST_INPUTS && (
        <Button icon="plus" quiet onClick={() => onChange([...inputs, { name: '', kind: 'text', about: '', required: true }])}>
          {form.addInput}
        </Button>
      )}
    </>
  )
}

/** What a test gives to a program: one field for each of its inputs, so that nobody has to write JSON. */
function GivenFields({ text, inputs, onChange }: { text: string; inputs: SkillInput[]; onChange: (text: string) => void }) {
  const t = useT()
  const { form } = t.skills
  const given = readGiven(text)
  if (!given) {
    return (
      <Field name={form.json}>{(id) => <TextBox id={id} className={css.code} spellCheck={false} value={text} onChange={(e) => onChange(e.target.value)} />}</Field>
    )
  }
  const put = (name: string, value: unknown) => onChange(writeGiven({ ...given, [name]: value } satisfies Given, inputs))
  return inputs
    .filter((input) => isInputName(input.name))
    .map(({ name, kind, about }) => {
      const value = given[name]
      if (kind === 'file') {
        const file = asFile(value)
        return (
          <Field key={name} name={about || name}>
            {(id) => (
              <div className={css.file}>
                <TextField
                  id={id}
                  placeholder={form.fileName}
                  maxLength={120}
                  value={file.name}
                  onChange={(e) => put(name, { ...file, name: e.target.value })}
                />
                <TextBox
                  className={css.code}
                  rows={3}
                  aria-label={form.fileText}
                  placeholder={form.fileText}
                  spellCheck={false}
                  value={file.text}
                  onChange={(e) => put(name, { ...file, text: e.target.value })}
                />
              </div>
            )}
          </Field>
        )
      }
      if (kind === 'yes_no') {
        return (
          <div key={name} className={css.switched}>
            <span>{about || name}</span>
            <Switch label={about || name} checked={value === true} onChange={(on) => put(name, on)} />
          </div>
        )
      }
      return (
        <Field key={name} name={about || name}>
          {(id) =>
            kind === 'number' ? (
              <TextField
                id={id}
                inputMode="decimal"
                defaultValue={typeof value === 'number' ? value : ''}
                onChange={(e) => {
                  const number = Number(e.target.value.replace(',', '.'))
                  put(name, e.target.value.trim() && Number.isFinite(number) ? number : undefined)
                }}
              />
            ) : (
              <TextBox id={id} rows={1} value={typeof value === 'string' ? value : ''} onChange={(e) => put(name, e.target.value)} />
            )
          }
        </Field>
      )
    })
}

function Form({ place, first, skill }: { place: string; first: SkillText; skill: Skill | null }) {
  const t = useT()
  const { form } = t.skills
  const id = useId()
  const navigate = useNavigate()
  const { busy, failed, change, mode } = useCreatorAct(t.skills.mode)
  const draft = useSkillDrafts((s) => s.drafts[place]) ?? draftFrom(first)
  const put = (wanted: Partial<SkillDraft>) => keepDraft(place, { ...draft, ...wanted })
  const { kind, inputs } = draft
  const tests = draft.tests[kind]
  const putTests = (next: typeof tests) => put({ tests: { ...draft.tests, [kind]: next } })
  const putTest = (i: number, wanted: Partial<(typeof tests)[number]>) =>
    putTests(tests.map((test, at) => (at === i ? { ...test, ...wanted } : test)))

  const putInputs = (next: SkillInput[], renamed?: [string, string]) => {
    // The program that nobody has touched yet follows its inputs, and the tests keep what they give.
    const program = draft.program.trim() === '' || draft.program === programFor(inputs) ? programFor(next) : draft.program
    const moved = draft.tests.program.map((test) => {
      const given = readGiven(test.given)
      if (!given || !renamed || !(renamed[0] in given)) return test
      const { [renamed[0]]: value, ...others } = given
      return { ...test, given: JSON.stringify({ ...others, [renamed[1]]: value }) }
    })
    put({ inputs: next, program, tests: { ...draft.tests, program: moved } })
  }
  const leave = () => {
    keepDraft(place, undefined)
    void navigate(skill ? skillPath(skill.id) : pathOf('skills'))
  }
  const save = () =>
    change(async () => {
      const text = textFrom(draft)
      const saved = await skills.alter(skill ? api.changeSkill(skill.id, text) : api.addSkill(text))
      keepDraft(place, undefined)
      say(form.saved)
      await navigate(skillPath(saved.id), { replace: true })
    })
  return (
    <>
      <form
        className={css.form}
        onSubmit={(e) => {
          e.preventDefault()
          if (!busy && isReady(draft)) save()
        }}
      >
        <Panel>
          <Field name={form.name}>
            {(at) => (
              <TextField id={at} maxLength={60} placeholder={form.namePlaceholder} value={draft.name} onChange={(e) => put({ name: e.target.value })} />
            )}
          </Field>
          <Field name={form.purpose}>
            {(at) => (
              <TextBox
                id={at}
                sentence
                rows={1}
                maxLength={400}
                placeholder={form.purposePlaceholder}
                value={draft.purpose}
                onChange={(e) => put({ purpose: e.target.value })}
              />
            )}
          </Field>
          <div className={css.field}>
            <span>{form.kind}</span>
            <Segmented
              label={form.kind}
              value={kind}
              options={(['guide', 'program'] as const).map((value) => ({ value, label: form.kinds[value] }))}
              onChange={(next: Kind) => put({ kind: next, program: draft.program || programFor(inputs) })}
            />
          </div>
        </Panel>

        <Panel>
          <Field name={kind === 'guide' ? form.guide : form.about}>
            {(at) => (
              <TextBox
                id={at}
                rows={kind === 'guide' ? 8 : 2}
                maxLength={30_000}
                placeholder={kind === 'guide' ? form.guidePlaceholder : form.aboutPlaceholder}
                value={draft.guide}
                onChange={(e) => put({ guide: e.target.value })}
              />
            )}
          </Field>
          {kind === 'program' && (
            <>
              <div className={css.field}>
                <span>{form.inputs}</span>
                <Inputs inputs={inputs} onChange={putInputs} />
              </div>
              <Field name={form.program} hint={form.programHint}>
                {(at) => (
                  <TextBox
                    id={at}
                    className={`${css.code} ${css.program}`}
                    rows={12}
                    maxLength={100_000}
                    spellCheck={false}
                    autoCapitalize="off"
                    value={draft.program}
                    onChange={(e) => put({ program: e.target.value })}
                  />
                )}
              </Field>
            </>
          )}
        </Panel>

        <Panel title={t.skills.tests}>
          <p className={page.muted}>{form.testsHint}</p>
          {tests.map((test, i) => (
            <fieldset key={i} className={css.test}>
              <legend>{form.test(i + 1)}</legend>
              {tests.length > 1 && (
                <IconButton icon="trash" label={`${form.drop}: ${form.test(i + 1)}`} onClick={() => putTests(tests.filter((_, at) => at !== i))} />
              )}
              {kind === 'guide' ? (
                <Field name={form.question}>
                  {(at) => <TextBox id={at} rows={2} maxLength={20_000} value={test.given} onChange={(e) => putTest(i, { given: e.target.value })} />}
                </Field>
              ) : (
                <GivenFields text={test.given} inputs={inputs} onChange={(given) => putTest(i, { given })} />
              )}
              <Field name={kind === 'guide' ? form.expectation : form.lines}>
                {(at) => (
                  <TextBox
                    id={at}
                    className={kind === 'guide' ? undefined : css.code}
                    rows={2}
                    maxLength={4000}
                    value={test.expect}
                    onChange={(e) => putTest(i, { expect: e.target.value })}
                  />
                )}
              </Field>
            </fieldset>
          ))}
          {tests.length < MOST_TESTS && (
            <Button icon="plus" quiet onClick={() => putTests([...tests, EMPTY_TEST])}>
              {form.addTest}
            </Button>
          )}
        </Panel>

        <Panel title={t.skills.access}>
          <div className={page.row}>
            <div>
              <h3 id={`${id}-local`}>{t.skills.fields.local_only}</h3>
              <p className={page.muted}>{form.localHint}</p>
            </div>
            <Switch labelledBy={`${id}-local`} checked={draft.local_only} onChange={(local_only) => put({ local_only })} />
          </div>
          {kind === 'program' && (
            <div className={page.row}>
              <div>
                <h3 id={`${id}-keep`}>{t.skills.fields.makes_files}</h3>
                <p className={page.muted}>{form.keepHint}</p>
              </div>
              <Switch labelledBy={`${id}-keep`} checked={draft.makes_files} onChange={(makes_files) => put({ makes_files })} />
            </div>
          )}
        </Panel>

        {failed && (
          <p role="alert" className={page.failed}>
            {errorText(t, failed)}
          </p>
        )}
        <div className={css.save}>
          <Button type="submit" icon="check" disabled={busy || !isReady(draft)}>
            {form.save}
          </Button>
          <Button quiet onClick={leave}>
            {t.chat.cancel}
          </Button>
          <p className={page.muted}>{form.saveHint}</p>
        </div>
      </form>
      {/* It has a form of its own, which must not stand inside this one. */}
      {mode}
    </>
  )
}

const isExample = (name: string | null): name is Example => EXAMPLES.some((which) => which === name)

/** Writes a new skill, or a new version of one. */
export function SkillEditor() {
  const t = useT()
  const navigate = useNavigate()
  const { id } = useParams()
  const [search] = useSearchParams()
  creator.useLoaded()
  const { value: all, failed } = skills.useLoaded()
  const skill = id === undefined ? null : all?.find((one) => one.id === id)
  const from = search.get('from')
  const version = skill && (skill.versions.find((one) => one.number === Number(search.get('v'))) ?? newestOf(skill))
  const first: SkillText = version
    ? {
        name: version.name,
        purpose: version.purpose,
        guide: version.guide,
        program: version.program,
        inputs: version.inputs,
        tests: version.tests,
        local_only: version.local_only,
        makes_files: version.makes_files,
      }
    : isExample(from)
      ? exampleText(t, from)
      : EMPTY
  const place = version ? `${id} ${version.number} ${version.made_at}` : `new ${from ?? ''}`
  return (
    <div className={page.scroll}>
      <div className={page.page}>
        <header className={source.head}>
          <Link to={skill ? skillPath(skill.id) : pathOf('skills')}>
            <Icon name="chevron" size={16} />
            {skill ? newestOf(skill).name : t.skills.back}
          </Link>
          <h1 tabIndex={-1}>{skill === undefined && (all ?? failed) ? errorText(t, failed ?? 'not_found') : id === undefined ? t.skills.create : t.skills.form.change}</h1>
        </header>
        {id === undefined && (
          <div className={css.from}>
            <span>{t.skills.begin}</span>
            <Select
              aria-label={t.skills.begin}
              value={isExample(from) ? from : ''}
              onChange={(e) => void navigate(e.target.value ? `?from=${e.target.value}` : '?', { replace: true })}
            >
              <option value="">{t.creator.nothing}</option>
              {EXAMPLES.map((which) => (
                <option key={which} value={which}>
                  {t.skills.examples[which].name}
                </option>
              ))}
            </Select>
          </div>
        )}
        {(id === undefined || skill) && <Form key={place} place={place} first={first} skill={skill ?? null} />}
      </div>
    </div>
  )
}
