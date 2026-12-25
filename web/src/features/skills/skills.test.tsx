import { screen, waitFor, within } from '@testing-library/react'
import type { Skill, SkillText, SkillVersion } from '../../api/client'
import en from '../../i18n/en'
import {
  answer, conversation, creatorState, failure, json, message, MODELS, skillOf, skillVersion, stepOf,
} from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

const text = en.skills
const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })
const field = (name: string) => screen.getByRole<HTMLInputElement>('textbox', { name })
const NOT_TESTED = { results: [], passed: false, tested_at: null }

/** A server that keeps skills, and changes them only in Creator Mode. Turning one off needs none. */
async function openSkills(path: string, first: Skill[] = [], handlers: Parameters<typeof openApp>[1] = {}) {
  let kept = first
  let until: number | null = null
  const find = (address: string) => kept.find((skill) => address.includes(skill.id))!
  const put = (skill: Skill) => {
    kept = kept.some((one) => one.id === skill.id) ? kept.map((one) => (one.id === skill.id ? skill : one)) : [...kept, skill]
    return json(skill)
  }
  const guarded = (work: (request: { path: string; body: unknown }) => Response) => (request: { path: string; body: unknown }) =>
    until === null ? failure('creator_only', 403) : work(request)
  const app = openApp(path, {
    'GET skills': ({ path: asked }) => json(asked === 'skills' ? kept : asked.includes('/changes') ? [] : { steps: [], next: null }),
    'POST skills': guarded(({ path: asked, body }) => {
      if (asked === 'skills') return put(skillOf([skillVersion({ ...(body as SkillText), ...NOT_TESTED })]))
      const skill = find(asked)
      if (asked.endsWith('/on')) {
        const { number } = body as { number: number }
        return put({
          ...skill,
          active: number,
          versions: skill.versions.map((one) => (one.number === number ? { ...one, was_on: true } : one)),
        })
      }
      const results = [{ passed: true, got: 'Fine', why: '', model: null, took_ms: 5 }]
      return put({
        ...skill,
        versions: skill.versions.map((one) =>
          asked.includes(`/versions/${one.number}/test`) ? { ...one, results, passed: true, tested_at: 5_000 } : one,
        ),
      })
    }),
    'PUT skills': guarded(({ path: asked, body }) => {
      const skill = find(asked)
      const number = skill.versions[0]!.number + 1
      return put({ ...skill, versions: [skillVersion({ ...(body as SkillText), ...NOT_TESTED, number }), ...skill.versions] })
    }),
    'DELETE skills': guarded(({ path: asked }) => {
      const skill = find(asked)
      const versions = asked.endsWith('/draft') ? skill.versions.slice(1) : []
      if (versions.length > 0) return put({ ...skill, versions })
      kept = kept.filter((one) => one !== skill)
      return asked.endsWith('/draft') ? json(null) : json(undefined, 204)
    }),
    'GET creator': () => json(creatorState({ until })),
    'POST creator/on': () => {
      until = Date.now() + 900_000
      return json({ token: 'token-1', until })
    },
    ...handlers,
  })
  const turnOff = (id: string) => app.server.on(`POST skills/${id}/off`, () => put({ ...find(id), active: null }))
  first.forEach((skill) => turnOff(skill.id))
  const calls = (method: string, start: string) => app.server.calls.filter((c) => c.method === method && c.path.startsWith(start))
  /** Turning on the mode is asked for on the way, and then the change is made. */
  const allow = async () => {
    const dialog = await screen.findByRole('dialog', { name: en.creator.on })
    expect(dialog).toHaveTextContent(text.mode)
    await app.user.click(within(dialog).getByRole('button', { name: en.creator.turnOn }))
  }
  return { ...app, calls, allow, now: () => kept }
}

const PROGRAM: Partial<SkillVersion> = {
  name: 'Add up',
  program: 'def run(file, column):\n    return "sum: 12"\n',
  inputs: [
    { name: 'file', kind: 'file', about: 'The file', required: true },
    { name: 'column', kind: 'text', about: 'The column', required: true },
  ],
  tests: [{ given: '{"file":{"name":"a.csv","text":"x\\n5"},"column":"x"}', expect: 'sum: 12' }],
}

describe('the list', () => {
  it('shows what waits, what is used and what is not', async () => {
    const proposed = skillOf([skillVersion({ name: 'Proposed', author: 'assistant', reason: 'It came up twice' })])
    const used = skillOf([skillVersion({ name: 'Used', was_on: true })], { active: 1, used: 3, failed: 1, last_used_at: 5_000 })
    const written = skillOf([skillVersion({ name: 'Written', ...NOT_TESTED })])
    await openSkills('/skills', [proposed, used, written])
    const panel = async (name: string) => within((await screen.findByRole('heading', { name })).closest('section')!)
    const waiting = await panel(text.groups.waiting)
    expect(waiting.getByRole('link', { name: 'Proposed' })).toBeInTheDocument()
    expect(waiting.getByRole('link', { name: text.review })).toHaveAttribute('href', `/skills/${proposed.id}`)
    // It is not turned on in passing.
    expect(waiting.queryByRole('switch')).not.toBeInTheDocument()
    const inUse = await panel(text.groups.on)
    expect(inUse.getByText(/used 3 times, it did not work once/)).toBeInTheDocument()
    expect(inUse.getByRole('switch', { name: text.use('Used') })).toHaveAttribute('aria-checked', 'true')
    const off = await panel(text.groups.off)
    expect(off.getByRole('switch', { name: text.use('Written') })).toBeDisabled()
    // Every page says that something waits.
    expect(screen.getByRole('link', { name: `${en.nav.skills}, ${text.groups.waiting}` })).toHaveAttribute('data-asks')
  })

  it('turns off at once, and on only in Creator Mode', async () => {
    const skill = skillOf([skillVersion({ was_on: true, made_at: 1_234 })], { active: 1 })
    const { user, calls, allow } = await openSkills('/skills', [skill])
    const use = () => screen.getByRole('switch', { name: text.use('Weekly report') })
    await screen.findByRole('heading', { name: text.groups.on })
    await user.click(use())
    await waitFor(() => expect(use()).toHaveAttribute('aria-checked', 'false'))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await user.click(use())
    expect(calls('POST', `skills/${skill.id}/on`)).toHaveLength(0)
    await allow()
    await waitFor(() => expect(use()).toHaveAttribute('aria-checked', 'true'))
    // The server is told which text was seen.
    expect(calls('POST', `skills/${skill.id}/on`).at(-1)?.body).toEqual({ number: 1, made_at: 1_234 })
  })

  it('offers something to begin with when there is nothing', async () => {
    const { user, path } = await openSkills('/skills')
    expect(await screen.findByText(text.noneHint)).toBeInTheDocument()
    await user.click(button(text.ask))
    expect(await screen.findByRole('textbox', { name: en.chat.input })).toHaveValue(text.askText)
    expect(path()).toBe('/')
  })
})

describe('one skill', () => {
  it('is tested and turned on, and its answers can be read', async () => {
    const skill = skillOf([skillVersion(NOT_TESTED)])
    const { user, calls, allow } = await openSkills(`/skills/${skill.id}`, [skill])
    expect(await screen.findByRole('heading', { level: 1, name: 'Weekly report' })).toBeInTheDocument()
    expect(button(text.turnOn)).toBeDisabled()
    await waitFor(() => expect(button(text.test)).toBeEnabled())
    expect(screen.getByText(text.testedBy('Small'))).toBeInTheDocument()
    await user.click(button(text.test))
    await allow()
    expect(await screen.findByText('Fine')).toBeInTheDocument()
    // A guide is tried by a model, and the user knows which.
    expect(calls('POST', `skills/${skill.id}/versions/1/test`)[0]?.body).toEqual({ model: 'fake/small' })
    await user.click(button(text.turnOn))
    expect(await screen.findByRole('button', { name: text.turnOff })).toBeInTheDocument()
    expect(screen.getByText(text.nowOn)).toBeInTheDocument()
  })

  it('says why a test did not pass', async () => {
    const results = [{ passed: false, got: 'Only one part', why: 'Risks are missing', model: 'Small', took_ms: 5 }]
    const skill = skillOf([skillVersion({ results, passed: false })])
    await openSkills(`/skills/${skill.id}`, [skill])
    expect(await screen.findByText('Risks are missing')).toBeInTheDocument()
    expect(screen.getByText('Only one part')).toBeInTheDocument()
    expect(screen.getByText(text.passed(0, 1))).toBeInTheDocument()
    expect(button(text.turnOn)).toBeDisabled()
  })

  it('says what a program may do, and needs no model for its tests', async () => {
    const skill = skillOf([skillVersion({ ...PROGRAM, needs: ['numpy', 'pandas'], missing: ['pandas'] })])
    const { user, calls, allow } = await openSkills(`/skills/${skill.id}`, [skill])
    for (const line of [text.rights.every, text.rights.files, text.rights.apart, text.rights.drops, text.rights.needs('numpy')]) {
      expect(await screen.findByText(line)).toBeInTheDocument()
    }
    expect(screen.getByText(text.rights.missing('pandas'))).toBeInTheDocument()
    expect(screen.getByText('a.csv')).toBeInTheDocument()
    await user.click(button(text.test))
    await allow()
    await waitFor(() => expect(calls('POST', `skills/${skill.id}/versions/1/test`)[0]?.body).toEqual({ model: null }))
  })

  it('leads from a proposal to where it came from, and can be refused', async () => {
    const talk = { id: 'c1', title: 'About the week' }
    const version = skillVersion({ author: 'assistant', reason: 'It came up twice', conversation: talk, influenced: true })
    const skill = skillOf([version])
    const { user, allow, path, now } = await openSkills(`/skills/${skill.id}`, [skill])
    expect(await screen.findByRole('heading', { name: text.proposal })).toBeInTheDocument()
    expect(screen.getByText('It came up twice')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'About the week' })).toHaveAttribute('href', '/c/c1')
    expect(screen.getByText(text.influenced)).toBeInTheDocument()
    await user.click(button(text.refuse))
    await allow()
    await waitFor(() => expect(path()).toBe('/skills'))
    expect(now()).toEqual([])
    expect(await screen.findByText(text.noneHint)).toBeInTheDocument()
  })

  it('goes back to an earlier version', async () => {
    const skill = skillOf([skillVersion({ number: 2, was_on: true, guide: 'New words' }), skillVersion({ was_on: true, made_at: 700 })], {
      active: 2,
    })
    const { user, allow, calls } = await openSkills(`/skills/${skill.id}`, [skill], {
      [`GET skills/${skill.id}/versions/1/changes`]: () =>
        json([{ field: 'guide', lines: [{ kind: 'gone', text: 'New words' }, { kind: 'new', text: 'Old words' }], hidden: 0 }]),
    })
    await user.click(await screen.findByRole('link', { name: text.version(1) }))
    const changes = await screen.findByLabelText(text.fields.guide)
    expect(changes).toHaveTextContent('− New words + Old words')
    expect(screen.getByRole('heading', { name: text.changes(2) })).toBeInTheDocument()
    await user.click(button(text.goBack))
    await allow()
    expect(await screen.findByRole('button', { name: text.turnOff })).toBeInTheDocument()
    expect(calls('POST', `skills/${skill.id}/on`)[0]?.body).toEqual({ number: 1, made_at: 700 })
  })

  it('is deleted only after a question', async () => {
    const skill = skillOf([skillVersion({ was_on: true })], { active: 1 })
    const { user, allow, calls, path } = await openSkills(`/skills/${skill.id}`, [skill])
    await user.click(await screen.findByRole('button', { name: text.remove }))
    await allow()
    const dialog = await screen.findByRole('dialog', { name: text.removeTitle })
    expect(calls('DELETE', 'skills')).toHaveLength(0)
    await user.click(within(dialog).getByRole('button', { name: text.remove }))
    await waitFor(() => expect(path()).toBe('/skills'))
    expect(calls('DELETE', `skills/${skill.id}`)).toHaveLength(1)
  })

  it('is not there', async () => {
    await openSkills('/skills/nowhere', [skillOf([skillVersion()])])
    expect(await screen.findByRole('heading', { level: 1, name: en.errors.not_found })).toBeInTheDocument()
  })
})

describe('writing one', () => {
  it('begins with an example, in which nobody has to write JSON', async () => {
    const { user, allow, calls, path } = await openSkills('/skills/new?from=column')
    expect(await screen.findByRole('textbox', { name: text.form.name })).toHaveValue(text.examples.column.name)
    await user.clear(field(text.examples.column.column))
    await user.type(field(text.examples.column.column), 'price')
    await user.click(button(text.form.save))
    await allow()
    await waitFor(() => expect(path()).toMatch(/^\/skills\/[0-9a-f]+$/))
    const saved = calls('POST', 'skills')[0]?.body as SkillText
    expect(JSON.parse(saved.tests![0]!.given)).toEqual({
      file: { name: 'december.csv', text: 'what,amount\nbread,5\nmilk,7.5\ntea,\n' },
      column: 'price',
    })
    // It is written and nothing more.
    expect(await screen.findByRole('button', { name: text.turnOn })).toBeDisabled()
  })

  it('can be saved once it says what it is for and how it is done', async () => {
    const { user, allow, calls } = await openSkills('/skills/new')
    const save = await screen.findByRole('button', { name: text.form.save })
    expect(save).toBeDisabled()
    await user.type(field(text.form.name), 'Greeting')
    await user.type(field(text.form.purpose), 'When a letter begins')
    await user.type(field(text.form.guide), 'Be warm.')
    expect(save).toBeEnabled()
    // Half a test is none.
    await user.type(field(text.form.question), 'Write to Lola')
    expect(save).toBeDisabled()
    await user.clear(field(text.form.question))
    await user.click(save)
    await allow()
    await waitFor(() => expect(calls('POST', 'skills')).toHaveLength(1))
    expect(calls('POST', 'skills')[0]?.body).toEqual({
      name: 'Greeting', purpose: 'When a letter begins', guide: 'Be warm.', program: null, inputs: [], tests: [],
      local_only: false, makes_files: false,
    } satisfies SkillText)
    expect(await screen.findByText(text.needsTests)).toBeInTheDocument()
  })

  it('writes the first line of a program from its inputs', async () => {
    const { user } = await openSkills('/skills/new')
    await user.click(await screen.findByRole('radio', { name: text.form.kinds.program }))
    expect(field(text.form.program).value).toMatch(/^def run\(\):/)
    await user.click(button(text.form.addInput))
    await user.type(field(text.form.inputName), 'price')
    expect(field(text.form.program).value).toMatch(/^def run\(price\):/)
    await user.selectOptions(screen.getByRole('combobox', { name: text.form.inputKind }), 'number')
    // One of its own is left alone.
    await user.type(field(text.form.program), '# mine')
    await user.type(field(text.form.inputName), 's')
    expect(field(text.form.program).value).toMatch(/^def run\(price\):/)
    await user.type(field('prices'), '2,5')
    expect(field('prices')).toHaveValue('2,5')
  })

  it('keeps what was not saved, and makes a new version of what is there', async () => {
    const skill = skillOf([skillVersion({ was_on: true })], { active: 1 })
    const { user, allow, router, calls } = await openSkills(`/skills/${skill.id}/edit`, [skill])
    await user.type(await screen.findByRole('textbox', { name: text.form.guide }), ' Be short.')
    await router.navigate('/memory')
    await router.navigate(`/skills/${skill.id}/edit`)
    expect(await screen.findByRole('textbox', { name: text.form.guide })).toHaveValue('Three parts: done, open, risks. Be short.')
    await user.click(button(text.form.save))
    await allow()
    await waitFor(() => expect(calls('PUT', `skills/${skill.id}`)).toHaveLength(1))
    // The one in use goes on as it was.
    expect(await screen.findByText(text.otherOn(1))).toBeInTheDocument()
    expect(await screen.findByText(text.same)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: text.drop })).toBeInTheDocument()
  })

  it('says what is wrong, and loses nothing', async () => {
    const { user, allow } = await openSkills('/skills/new?from=report', [], {
      'POST skills': () => failure('name_taken', 409),
    })
    await user.click(await screen.findByRole('button', { name: text.form.save }))
    await allow()
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.name_taken)
    expect(field(text.form.name)).toHaveValue(text.examples.report.name)
  })
})

describe('in a conversation', () => {
  const steps = (count: number) => Array.from({ length: count }, () => stepOf({ tool: 'read_file' }))
  const LARGE = {
    ...MODELS,
    providers: MODELS.providers.map((provider) => ({
      ...provider,
      models: provider.models.map((model) => ({ ...model, context: 64_000 })),
    })),
  }
  function talkWith(values: Parameters<typeof answer>[0], models = LARGE, all: Skill[] = []) {
    const question = message({ content: 'Do it' })
    const talk = conversation([question, answer({ parent_id: question.id, content: 'Done.', ...values })])
    return openSkills(`/c/${talk.id}`, all, {
      [`GET conversations/${talk.id}`]: () => json(talk),
      'GET models': () => json(models),
      'POST messages': () => failure('timeout', 504),
    })
  }

  it('a proposal stands below the answer that made it', async () => {
    const skill = skillOf([skillVersion({ author: 'assistant', reason: 'It came up twice' })])
    const proposing = stepOf({
      tool: 'propose_skill', effect: 'none', touched: [{ kind: 'skill', name: 'Weekly report', address: null, id: skill.id, change: null }],
    })
    await talkWith({ steps: [proposing] }, LARGE, [skill])
    expect(await screen.findByText(`${text.offered}: Weekly report`)).toBeInTheDocument()
    expect(screen.getByText(text.passed(1, 1))).toBeInTheDocument()
    expect(screen.getByRole('link', { name: text.review })).toHaveAttribute('href', `/skills/${skill.id}`)
  })

  it('work in many steps can be made a skill', async () => {
    const { user, calls } = await talkWith({ steps: steps(5) })
    await user.click(await screen.findByRole('button', { name: text.fromThis }))
    await waitFor(() => expect(calls('POST', 'messages')[0]?.body).toMatchObject({ text: text.fromThisText }))
  })

  it.each([
    ['little work', { steps: steps(4) }, LARGE],
    ['a model that is too small for it', { steps: steps(6) }, MODELS],
    ['work that broke off', { steps: steps(6), status: 'stopped' as const }, LARGE],
  ])('is not offered for %s', async (_, values, models) => {
    await talkWith(values, models)
    expect(await screen.findByRole('button', { name: en.chat.again })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: text.fromThis })).not.toBeInTheDocument()
  })
})
