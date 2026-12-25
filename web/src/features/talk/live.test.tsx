import { act, screen, waitFor } from '@testing-library/react'
import type { LiveState } from '../../api/client'
import en from '../../i18n/en'
import { endLive, useLive } from '../../state/live'
import { failure } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => {
  endLive()
  vi.unstubAllGlobals()
})

const button = (name: string) => screen.getByRole('button', { name })

/** A server that lets the test say what is on the screen. */
function watched() {
  let to: ReadableStreamDefaultController<Uint8Array> | null = null
  const left = vi.fn()
  const say = (text: string) => to!.enqueue(new TextEncoder().encode(text))
  return {
    left,
    answer: () =>
      new Response(new ReadableStream<Uint8Array>({ start: (controller) => void (to = controller), cancel: left })),
    sees: (state: Partial<LiveState>) =>
      say(`\n${JSON.stringify({ on: true, ended: null, program: null, title: null, hidden: false, ...state })}\n`),
    close: () => to!.close(),
  }
}

it('watches the screen until the user ends it', async () => {
  const eye = watched()
  const { user, server } = openApp('/', { 'POST desktop/live': eye.answer })
  await user.click(await screen.findByRole('button', { name: en.live.start }))
  expect(await screen.findByText(en.live.starting)).toBeInTheDocument()
  expect(server.calls.find((call) => call.path === 'desktop/live')?.body).toEqual({ language: 'en' })
  act(() => eye.sees({ program: 'Firefox', title: 'News' }))
  expect(await screen.findByText(en.live.sees)).toBeInTheDocument()
  expect(screen.getByText('Firefox: News')).toBeInTheDocument()
  act(() => eye.sees({}))
  expect(await screen.findByText(en.live.nothing)).toBeInTheDocument()
  // The button in the row of tools, and the one beside what it sees.
  await user.click(screen.getAllByRole('button', { name: en.live.end })[0]!)
  await waitFor(() => expect(eye.left).toHaveBeenCalled())
  expect(screen.queryByText(en.live.nothing)).not.toBeInTheDocument()
  expect(button(en.live.start)).toHaveAttribute('aria-pressed', 'false')
})

it('says why it has stopped by itself', async () => {
  const eye = watched()
  const { user } = openApp('/', { 'POST desktop/live': eye.answer })
  await user.click(await screen.findByRole('button', { name: en.live.start }))
  act(() => eye.sees({ program: 'Firefox', title: 'News' }))
  await screen.findByText(en.live.sees)
  act(() => {
    eye.sees({ on: false, ended: 'sign' })
    eye.close()
  })
  expect(await screen.findByText(en.live.ended.sign)).toBeInTheDocument()
  expect(button(en.live.start)).toHaveAttribute('aria-pressed', 'false')
  await user.click(screen.getAllByRole('button', { name: en.shell.close }).at(-1)!)
  expect(screen.queryByText(en.live.ended.sign)).not.toBeInTheDocument()
})

it('notices that the connection has broken', async () => {
  const eye = watched()
  const { user } = openApp('/', { 'POST desktop/live': eye.answer })
  await user.click(await screen.findByRole('button', { name: en.live.start }))
  act(() => eye.sees({ program: 'Firefox', title: 'News' }))
  await screen.findByText(en.live.sees)
  act(() => eye.close())
  expect(await screen.findByText(en.live.ended.lost)).toBeInTheDocument()
  expect(useLive.getState().sees).toBeNull()
})

it('shows where it can be allowed', async () => {
  const { user } = openApp('/', { 'POST desktop/live': () => failure('protected', 403) })
  await user.click(await screen.findByRole('button', { name: en.live.start }))
  expect(await screen.findByText(en.live.forbidden)).toBeInTheDocument()
  expect(screen.getByRole('link', { name: en.live.allow })).toHaveAttribute('href', '/security')
})

it('can be turned on where the computer is controlled', async () => {
  const eye = watched()
  const { user } = openApp('/computer', { 'POST desktop/live': eye.answer })
  expect(await screen.findByText(en.live.limits)).toBeInTheDocument()
  await user.click(button(en.live.start))
  act(() => eye.sees({ program: 'Mousepad', title: 'list.txt' }))
  expect(await screen.findByText('Mousepad: list.txt')).toBeInTheDocument()
})
