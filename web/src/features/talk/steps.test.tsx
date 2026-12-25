import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import type { Message, Step } from '../../api/client'
import en from '../../i18n/en'
import { useAssistant } from '../../state/assistant'
import { answer, conversation, creatorState, failure, given, json, message, permissionsWith, previewOf, RunStream, stepOf } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'
import { shown } from './visible'

beforeEach(forgetEverything)
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })
const field = () => screen.getByRole<HTMLTextAreaElement>('textbox', { name: en.chat.input })

async function openTalk(messages: Message[], handlers: Parameters<typeof openApp>[1] = {}) {
  const talk = conversation(messages)
  const app = openApp(`/c/${talk.id}`, { [`GET conversations/${talk.id}`]: () => json(talk), ...handlers })
  await screen.findByRole('heading', { level: 1, name: talk.title })
  return { ...app, talk, posted: (path: string) => app.server.calls.filter((c) => c.method === 'POST' && c.path === path) }
}

/** An answer that is being worked on. */
async function working(values: Partial<Message> = {}, handlers: Parameters<typeof openApp>[1] = {}) {
  const question = message({ content: 'Fayl yoz' })
  const reply = answer({ parent_id: question.id, status: 'running', finish: null, finished_at: null, ...values })
  const run = new RunStream()
  run.first = { type: 'snapshot', message: reply, phase: 'acting', since: Date.now() }
  const app = await openTalk([question, reply], { [`GET runs/${reply.id}/events`]: () => run.connect(), ...handlers })
  await waitFor(() => expect(run.open).toBe(1))
  return { ...app, reply, run, tell: (event: Parameters<typeof run.send>[0]) => act(() => run.send(event)) }
}

/** The buttons of a question answer only after a moment. */
async function armed() {
  await waitFor(() => expect(button(en.approval.no)).not.toHaveAttribute('aria-disabled'), { timeout: 2000 })
}

describe('steps in an answer', () => {
  const question = message({ content: 'Nechta fayl bor?' })
  const looked = stepOf({ tool: 'list_files', about: 'Hujjatlar', at: 5 })
  const counted = stepOf({ tool: 'calculate', about: '3 + 4', at: 5, status: 'failed', error: 'bad_arguments' })
  const reply = answer({ parent_id: question.id, content: 'Hozir\n\nYettita.', steps: [looked, counted] })

  it('stand between the words where they were done, folded', async () => {
    const { user } = await openTalk([question, reply])
    const line = button(`${en.steps.count(2)}, ${en.steps.failures(1)}`)
    expect(line).toHaveAttribute('aria-expanded', 'false')
    const place = (node: HTMLElement) => node.compareDocumentPosition(line)
    expect(place(screen.getByText('Hozir'))).toBe(Node.DOCUMENT_POSITION_FOLLOWING)
    expect(place(screen.getByText('Yettita.'))).toBe(Node.DOCUMENT_POSITION_PRECEDING)
    await user.click(line)
    const rows = within(screen.getByRole('list', { name: en.steps.title })).getAllByRole('listitem')
    expect(rows.map((row) => row.textContent)).toEqual([
      `${en.steps.names.list_files} Hujjatlar`,
      `${en.steps.names.calculate} 3 + 4${en.errors.bad_arguments}`,
    ])
  })

  it('show exactly what was asked for and what came of it', async () => {
    const details = {
      step: looked,
      conversation: { id: 'c', title: 'x' },
      model: 'fake/small',
      arguments: '{"path": "Hujjatlar", "depth": null}',
      result: '<result id="ab12">\nbir.txt\u202e\niki.txt\n</result id="ab12">',
    }
    const alone = answer({ parent_id: question.id, content: 'Hozir', steps: [looked] })
    const { user } = await openTalk([question, alone], { [`GET steps/${looked.id}`]: () => json(details) })
    // One step needs no folding.
    await user.click(button(`${en.steps.names.list_files} Hujjatlar`))
    expect(await screen.findByText('path: Hujjatlar')).toBeInTheDocument()
    expect(screen.getByText(/bir\.txt/).textContent).toBe('bir.txt[U+202E]\niki.txt')
  })

  it('tell what changed on the computer, and take it back', async () => {
    const file = { kind: 'file', name: 'hisobot.txt', address: '/home/x/hisobot.txt', id: null } as const
    const made = stepOf({ tool: 'write_file', about: 'hisobot.txt', at: 0, undo: 'possible', touched: [{ ...file, change: 'made' }] })
    const changed = stepOf({ tool: 'edit_file', about: 'hisobot.txt', at: 0, undo: 'possible', touched: [{ ...file, change: 'changed' }] })
    const done = answer({ parent_id: question.id, content: 'Tayyor', steps: [made, changed] })
    const { user, posted } = await openTalk([question, done], {
      [`POST tasks/${done.id}/undo`]: () => json([changed, made].map((step) => ({ ...step, undo: 'done' }))),
    })
    const box = screen.getByRole('region', { name: en.steps.changes })
    // It is one file, and it is new, although it was changed afterwards.
    expect(within(box).getAllByRole('listitem').map((item) => item.textContent)).toEqual([`${en.steps.change.made} hisobot.txt`])
    expect(within(box).getByRole('link')).toHaveAttribute('href', `/api/steps/${changed.id}/file?number=0`)
    await user.click(within(box).getByRole('button', { name: en.steps.undoAll }))
    expect(posted(`tasks/${done.id}/undo`)).toHaveLength(1)
    await waitFor(() => expect(screen.queryByRole('region', { name: en.steps.changes })).not.toBeInTheDocument())
  })

  it('say why taking something back did not work', async () => {
    const step = stepOf({ tool: 'write_file', about: 'a.txt', undo: 'possible' })
    const { user } = await openTalk([question, answer({ parent_id: question.id, content: 'x', steps: [step] })], {
      [`POST steps/${step.id}/undo`]: () => failure('changed', 409),
    })
    await user.click(button(`${en.steps.undo}: ${en.steps.names.write_file}: a.txt`))
    expect(await screen.findByText(en.errors.changed)).toBeInTheDocument()
  })

  it('wait until the words that were added have been read', async () => {
    const held = stepOf({ tool: 'write_file', about: 'a.txt', status: 'refused', reasons: ['said'] })
    await openTalk([question, answer({ parent_id: question.id, content: 'x', steps: [held] })])
    expect(screen.getByText(en.steps.saidFirst)).toBeInTheDocument()
    expect(screen.queryByText(en.steps.status.refused)).not.toBeInTheDocument()
  })

  it('say that a step was left out because it had just been done', async () => {
    const again = stepOf({ tool: 'check_code', about: '', status: 'refused', reasons: ['repeated'] })
    await openTalk([question, answer({ parent_id: question.id, content: 'x', steps: [again] })])
    expect(screen.getByText(en.steps.doneBefore)).toBeInTheDocument()
    expect(screen.queryByText(en.steps.status.refused)).not.toBeInTheDocument()
  })

  it('do not hide that a file is only spoken of', async () => {
    await openTalk([question, answer({ parent_id: question.id, content: 'work/a.txt tayyor', absent: ['work/a.txt'] })])
    expect(screen.getByText(en.steps.absent('work/a.txt'))).toBeInTheDocument()
  })

  it('say why an answer ended early', async () => {
    await openTalk([question, answer({ parent_id: question.id, content: 'x', halted: 'steps' })])
    expect(screen.getByText(en.steps.halted.steps)).toBeInTheDocument()
  })
})

describe('while the assistant works', () => {
  it('shows each step and the plan as they change', async () => {
    const { reply, tell } = await working()
    const step = stepOf({ tool: 'write_file', about: 'a.txt', status: 'running', at: 6, ended_at: null })
    tell({ type: 'text', text: 'Hozir.' })
    tell({ type: 'plan', plan: [{ text: 'Yozish', state: 'doing' }, { text: 'Tekshirish', state: 'open' }] })
    tell({ type: 'step', step })
    expect(await screen.findByText('Hozir.')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: `${en.steps.plan}. ${en.steps.planDone(0, 2)}` })).toBeInTheDocument()
    expect(screen.getByText('Yozish').closest('li')).toHaveAttribute('aria-current', 'step')
    const row = screen.getByRole('list', { name: en.steps.title })
    expect(row).toHaveTextContent('a.txt')
    expect(useAssistant.getState().state).toBe('executing')

    tell({ type: 'plan', plan: [{ text: 'Yozish', state: 'done' }, { text: 'Tekshirish', state: 'doing' }] })
    await waitFor(() => expect(useAssistant.getState().progress).toBe(0.5))
    tell({ type: 'step', step: { ...step, status: 'done', ended_at: Date.now() } })
    tell({ type: 'phase', phase: 'writing', since: Date.now() })
    await waitFor(() => expect(useAssistant.getState().state).toBe('answering'))
    const done = { ...step, status: 'done' as const }
    tell({ type: 'done', message: { ...reply, status: 'complete', content: 'Hozir. Tayyor.', steps: [done] } })
    expect(await screen.findByText('Tayyor.')).toBeInTheDocument()
    await waitFor(() => expect(useAssistant.getState().state).toBe('idle'))
  })

  it('takes words for it, which are read before the next step', async () => {
    const said = stepOf({ tool: 'said', about: 'Rus tilida yoz', status: 'waiting', ended_at: null })
    const { user, tell, reply, posted } = await working({ steps: [stepOf({ tool: 'clock' })] }, {
      'POST runs/': () => json(said, 201),
    })
    await user.type(field(), 'Rus tilida yoz{Enter}')
    expect(posted(`runs/${reply.id}/tell`)[0]?.body).toEqual({ text: 'Rus tilida yoz' })
    expect(field()).toHaveValue('')
    expect(await screen.findByText(en.steps.queued)).toBeInTheDocument()
    // The server says it too. It is there only once.
    tell({ type: 'step', step: said })
    expect(screen.getAllByText('Rus tilida yoz')).toHaveLength(1)
    tell({ type: 'step', step: { ...said, status: 'done' } })
    await waitFor(() => expect(screen.queryByText(en.steps.queued)).not.toBeInTheDocument())
    expect(screen.getByText('Rus tilida yoz')).toBeInTheDocument()
  })

  it('keeps the words when they came too late', async () => {
    const { user } = await working({}, { 'POST runs/': () => failure('changed', 409) })
    await user.type(field(), 'Yana{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.changed)
    expect(field()).toHaveValue('Yana')
  })

  it('rests on request, and goes on', async () => {
    const { user, tell, reply, posted } = await working({ steps: [stepOf({ tool: 'clock' })] }, { 'POST runs/': () => json(true) })
    await user.click(button(en.steps.pause))
    expect(posted(`runs/${reply.id}/pause`)).toHaveLength(1)
    expect(await screen.findByText(en.steps.pausing)).toBeInTheDocument()
    tell({ type: 'phase', phase: 'paused', since: Date.now() })
    expect(await screen.findByText(en.steps.paused)).toBeInTheDocument()
    // Nothing happens now, so nothing is shown as happening.
    expect(useAssistant.getState().state).toBe('idle')
    await user.click(screen.getAllByRole('button', { name: en.steps.resume })[0]!)
    expect(posted(`runs/${reply.id}/resume`)).toHaveLength(1)
    tell({ type: 'phase', phase: 'acting', since: Date.now() })
    await waitFor(() => expect(screen.queryByText(en.steps.paused)).not.toBeInTheDocument())
  })
})

describe('a question for permission', () => {
  const asks = (values: Partial<Step> = {}) =>
    stepOf({
      tool: 'delete_files', about: 'eski.txt', status: 'asking', ended_at: null, reasons: ['deletes'], effect: 'change',
      preview: previewOf({ paths: [['/home/x/eski.txt', null]] }), ...values,
    })

  it('shows what would happen, and answers only after a moment', async () => {
    const step = asks()
    const { tell, posted } = await working({}, { 'POST steps/': () => json(undefined, 204) })
    tell({ type: 'phase', phase: 'asking', since: Date.now() })
    tell({ type: 'step', step })
    const card = await screen.findByRole('group', { name: `${en.approval.title}: ${en.steps.names.delete_files}` })
    expect(card).toHaveTextContent('/home/x/eski.txt')
    expect(card).toHaveTextContent(en.approval.reasons.deletes)
    expect(useAssistant.getState().state).toBe('awaiting_permission')
    // Whoever was typing or clicking goes on doing that.
    expect(card).not.toContainElement(document.activeElement as HTMLElement)
    fireEvent.click(button(en.approval.once))
    expect(posted(`steps/${step.id}/decide`)).toHaveLength(0)
    await armed()
    expect(screen.queryByRole('button', { name: en.approval.task })).not.toBeInTheDocument()
    fireEvent.click(button(en.approval.once))
    await waitFor(() => expect(posted(`steps/${step.id}/decide`)[0]?.body).toEqual({ decision: 'once', words: '' }))
    tell({ type: 'step', step: { ...step, status: 'running', preview: null } })
    tell({ type: 'phase', phase: 'acting', since: Date.now() })
    await waitFor(() => expect(screen.queryByText(en.approval.title, { exact: false })).not.toBeInTheDocument())
    expect(useAssistant.getState().state).toBe('executing')
  })

  it('can be answered with "always", which says what that covers and needs Creator Mode', async () => {
    const step = asks({
      tool: 'run_command', effect: 'command', reasons: ['command', 'address'],
      preview: previewOf({ code: 'ping example.org', for_task: true, always: ['commands', 'internet'] }),
    })
    // Somebody has taken back the internet on another page meanwhile.
    const now = given({ autonomy: 'full', commands: true, web: false, always: ['files'] })
    let until: number | null = null
    const { user, tell, posted, server } = await working({}, {
      'GET permissions': () => json(permissionsWith({ permissions: now })),
      'PUT permissions': ({ body }) => json(permissionsWith({ permissions: body as typeof now })),
      'GET creator': () => json(creatorState({ until })),
      'POST creator/on': () => json({ token: 'token-1', until: (until = Date.now() + 900_000) }),
      'POST steps/': () => json(undefined, 204),
    })
    tell({ type: 'step', step })
    await screen.findByText('ping example.org')
    await armed()
    await user.click(button(en.approval.forGood.offer))
    const wider = screen.getByRole('group', { name: en.approval.forGood.title })
    const { commands, internet, erase } = en.security.always.kinds
    expect(wider).toHaveTextContent(commands.name)
    expect(wider).toHaveTextContent(internet.about)
    expect(wider).not.toHaveTextContent(erase.name)
    // A second click right away must not say yes, and one can go back.
    fireEvent.click(button(en.approval.forGood.yes))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await user.click(within(wider).getByRole('button', { name: en.chat.cancel }))
    expect(button(en.approval.once)).toBeEnabled()
    await user.click(button(en.approval.forGood.offer))
    await waitFor(() => expect(button(en.approval.forGood.yes)).not.toHaveAttribute('aria-disabled'), { timeout: 2000 })
    await user.click(button(en.approval.forGood.yes))
    const mode = await screen.findByRole('dialog', { name: en.creator.on })
    expect(posted(`steps/${step.id}/decide`)).toHaveLength(0)
    await user.click(within(mode).getByRole('button', { name: en.creator.turnOn }))
    await waitFor(() => expect(posted(`steps/${step.id}/decide`)[0]?.body).toEqual({ decision: 'once', words: '' }))
    const [put] = server.calls.filter((c) => c.method === 'PUT' && c.path === 'permissions')
    expect(put).toMatchObject({ body: { ...now, always: ['files', 'commands', 'internet'] }, headers: { 'x-argus-creator': 'token-1' } })
  })

  it('is not offered "always" where nothing settles it for good', async () => {
    const { tell } = await working()
    tell({ type: 'step', step: asks({ reasons: ['deletes', 'secret'] }) })
    await screen.findByText('/home/x/eski.txt')
    expect(screen.queryByRole('button', { name: en.approval.forGood.offer })).not.toBeInTheDocument()
  })

  it('says afterwards that it was not asked', async () => {
    const question = message({ content: 'Oʻchir' })
    const steps = [
      stepOf({ tool: 'delete_files', about: 'eski.txt', reasons: ['deletes'] }),
      stepOf({ tool: 'delete_files', about: 'yangi.txt', reasons: ['deletes'], decision: 'once' }),
    ]
    const { user } = await openTalk([question, answer({ parent_id: question.id, steps })])
    await user.click(button(en.steps.count(2)))
    const rows = within(screen.getByRole('list', { name: en.steps.title })).getAllByRole('listitem')
    expect(rows.map((row) => row.textContent!.includes(en.steps.notAsked))).toEqual([true, false])
  })

  it('takes words with a no, and then offers nothing else', async () => {
    const step = asks({ preview: previewOf({ address: 'https://example.org/a', for_task: true }) })
    const { user, tell, posted } = await working({}, { 'POST steps/': () => json(undefined, 204) })
    tell({ type: 'step', step })
    await screen.findByText('https://example.org/a')
    await armed()
    expect(button(en.approval.task)).toBeEnabled()
    await user.type(screen.getByRole('textbox', { name: en.approval.words }), 'Boshqa sayt')
    expect(screen.queryByRole('button', { name: en.approval.once })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: en.approval.task })).not.toBeInTheDocument()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(posted(`steps/${step.id}/decide`)[0]?.body).toEqual({ decision: 'no', words: 'Boshqa sayt' }))
  })

  it('does not take Enter in the empty field for an answer', async () => {
    const step = asks()
    const { user, tell, posted } = await working()
    tell({ type: 'step', step })
    await screen.findByText('/home/x/eski.txt')
    await armed()
    await user.type(screen.getByRole('textbox', { name: en.approval.words }), '{Enter}')
    expect(posted(`steps/${step.id}/decide`)).toHaveLength(0)
  })

  it('shows the program and the picture of a click, and names the text for what it is', async () => {
    const step = asks({
      tool: 'click', effect: 'control', about: 'Save', reasons: ['weighty', 'others'],
      preview: previewOf({ program: 'Mousepad: list.txt', picture: 'mark-1' }),
    })
    const { tell } = await working()
    tell({ type: 'step', step })
    const card = await screen.findByRole('group', { name: `${en.approval.title}: ${en.steps.names.click}` })
    expect(card).toHaveTextContent('Mousepad: list.txt')
    expect(card).toHaveTextContent(en.approval.reasons.weighty)
    expect(within(card).getByRole('img', { name: en.approval.place })).toHaveAttribute('src', `/api/steps/${step.id}/picture?mark-1`)
    tell({ type: 'step', step: { ...step, status: 'done', preview: null } })
    // The picture is only there while the question is.
    await waitFor(() => expect(screen.queryByRole('img', { name: en.approval.place })).not.toBeInTheDocument())

    tell({ type: 'step', step: asks({ ...step, id: 'dragged', tool: 'drag', preview: previewOf({ program: 'Mousepad: list.txt', picture: 'mark-2' }) }) })
    expect(await screen.findByRole('img', { name: en.approval.way })).toBeInTheDocument()
    tell({ type: 'step', step: { ...step, id: 'dragged', tool: 'drag', status: 'done', preview: null } })

    const looks = asks({
      tool: 'look_at_screen', effect: 'screen', about: '', reasons: ['screen'],
      preview: previewOf({ program: 'Mousepad: list.txt', picture: 'mark-2', code: 'button "Save"' }),
    })
    tell({ type: 'step', step: looks })
    expect(await screen.findByLabelText(en.approval.sent, { selector: 'pre' })).toHaveTextContent('button "Save"')
    expect(screen.getByRole('img', { name: en.approval.sent })).toHaveAttribute('src', `/api/steps/${looks.id}/picture?mark-2`)

    const runs = asks({
      tool: 'run_command', effect: 'command', about: 'ls', reasons: ['command'], preview: previewOf({ code: 'ls -la ~/Hujjatlar' }),
    })
    tell({ type: 'step', step: { ...looks, status: 'done', preview: null } })
    tell({ type: 'step', step: runs })
    expect(await screen.findByLabelText(en.approval.command)).toHaveTextContent('ls -la ~/Hujjatlar')
  })

  it('keeps the question when the server cannot be sure that it was the user', async () => {
    const step = asks()
    const { tell, posted } = await working({}, { 'POST steps/': () => failure('not_by_hand', 409) })
    tell({ type: 'step', step })
    await screen.findByText('/home/x/eski.txt')
    await armed()
    fireEvent.click(button(en.approval.once))
    expect(await screen.findByText(en.errors.not_by_hand)).toBeInTheDocument()
    // It is never sent a second time by itself.
    expect(posted(`steps/${step.id}/decide`)).toHaveLength(1)
    expect(button(en.approval.once)).toBeInTheDocument()
  })

  it('shows changed lines, the program, and characters that hide', async () => {
    const step = asks({
      preview: previewOf({
        lines: [{ kind: 'gone', text: 'narxi 10' }, { kind: 'new', text: 'narxi\u200b 20' }],
        hidden: 3,
        code: 'print(1)',
      }),
    })
    const { tell } = await working()
    tell({ type: 'step', step })
    const lines = await screen.findByLabelText(en.approval.lines)
    expect(lines.textContent).toBe('− narxi 10\n+ narxi[U+200B] 20\n')
    expect(screen.getByLabelText(en.approval.code)).toHaveTextContent('print(1)')
    expect(screen.getByText(en.approval.hidden(3))).toBeInTheDocument()
    expect(screen.getByText(en.approval.invisible)).toBeInTheDocument()
  })
})

it('writes out what cannot be seen, and leaves everything else as it is', () => {
  expect(shown('oʻzbekcha, русский, 日本 😀\n\ttab')).toBe('oʻzbekcha, русский, 日本 😀\n\ttab')
  expect(shown('a\u202eb\u0007\u{e0041}')).toBe('a[U+202E]b[U+0007][U+E0041]')
})
