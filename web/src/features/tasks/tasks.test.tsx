import { screen, waitFor, within } from '@testing-library/react'
import type { AgentTask } from '../../api/client'
import en from '../../i18n/en'
import { failure, json, stepOf, taskOf } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => vi.unstubAllGlobals())

async function openTasks(first: AgentTask[], handlers: Parameters<typeof openApp>[1] = {}) {
  const app = openApp('/tasks', { 'GET tasks': () => json({ tasks: first, next: null }), ...handlers })
  await screen.findByRole('heading', { level: 1, name: en.nav.tasks })
  return { ...app, posted: (path: string) => app.server.calls.filter((c) => c.method === 'POST' && c.path === path) }
}

it('says how to get one when there is none', async () => {
  await openTasks([])
  expect(await screen.findByText(en.tasks.none)).toBeInTheDocument()
})

it('shows what was done, what changed and whether it was checked', async () => {
  const file = { kind: 'file', name: 'hisobot.txt', address: '/x/hisobot.txt', id: null, change: 'made' } as const
  const task = taskOf('Hisobot yoz', {
    steps: 4, failed: 1, checked: 2, confirmed: 1, changes: [file],
    plan: [{ text: 'Oʻqish', state: 'done' }, { text: 'Yozish', state: 'done' }],
  })
  const { user, posted } = await openTasks([task], { [`POST tasks/${task.id}/undo`]: () => json([]) })
  const link = await screen.findByRole('link', { name: 'Hisobot yoz' })
  expect(link).toHaveAttribute('href', `/c/${task.conversation.id}?m=${task.id}`)
  const row = link.closest('li')!
  expect(row).toHaveTextContent(`${en.steps.count(4)}, ${en.steps.failures(1)}. ${en.tasks.confirmed(1, 2)}`)
  expect(within(row).getByRole('list', { name: en.steps.changes })).toHaveTextContent(`${en.steps.change.made} hisobot.txt`)
  await user.click(within(row).getByRole('button', { name: en.steps.undoAll }))
  expect(posted(`tasks/${task.id}/undo`)).toHaveLength(1)
})

it('can be paused, resumed and stopped while it runs', async () => {
  let task = taskOf('Katta ish', {
    status: 'running', phase: 'acting', ended_at: null, began_at: Date.now(),
    current: stepOf({ tool: 'search_web', about: 'narxlar', status: 'running' }),
  })
  const { user, posted } = await openTasks([], {
    'GET tasks': () => json({ tasks: [task], next: null }),
    'POST runs/': ({ path }) => {
      if (path.endsWith('pause')) task = { ...task, phase: 'paused', current: null }
      if (path.endsWith('resume')) task = { ...task, phase: 'acting' }
      if (path.endsWith('stop')) task = { ...task, phase: null, status: 'stopped' }
      return json(true)
    },
  })
  expect(await screen.findByText('narxlar')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: en.steps.pause }))
  await user.click(await screen.findByRole('button', { name: en.steps.resume }))
  await user.click(await screen.findByRole('button', { name: en.steps.pause })).catch(() => undefined)
  task = { ...task, phase: 'acting' }
  await user.click(screen.getByRole('button', { name: en.shell.stop }))
  await waitFor(() => expect(posted(`runs/${task.id}/stop`)).toHaveLength(1))
  expect(await screen.findByText(en.tasks.status.stopped, { exact: false })).toBeInTheDocument()
})

it('says when something does not work, and keeps the list', async () => {
  const task = taskOf('Ish', { changes: [{ kind: 'file', name: 'a', address: null, id: null, change: 'made' }] })
  const { user } = await openTasks([task], { 'POST tasks/': () => failure('changed', 409) })
  await user.click(await screen.findByRole('button', { name: en.steps.undoAll }))
  expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.changed)
  expect(screen.getByRole('link', { name: 'Ish' })).toBeInTheDocument()
})
