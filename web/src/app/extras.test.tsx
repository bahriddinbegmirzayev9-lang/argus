import { screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'
import { forgetEverything, openApp } from '../testing/openApp'

beforeEach(() => {
  forgetEverything()
  delete document.documentElement.dataset.extras
})

const GONE = /Creator|Learning Center|\bskills?\b/i

describe('without the extras', () => {
  it('has no way to their sections', async () => {
    openApp()
    const navigation = await screen.findByRole('navigation', { name: 'Main navigation' })
    expect(within(navigation).getByRole('link', { name: 'Security' })).toBeInTheDocument()
    expect(within(navigation).queryByRole('link', { name: GONE })).toBeNull()
  })

  it.each(['/skills', '/skills/new', '/learning', '/learning/tests', '/knowledge', '/creator'])('leads from %s to the start', async (path) => {
    const app = openApp(path)
    await waitFor(() => expect(app.path()).toBe('/'))
  })

  it.each(['/', '/security', '/settings', '/memory', '/computer', '/spatial', '/command-center', '/tasks', '/voice', '/gesture'])(
    'does not speak of them on %s, nor ask the server for them',
    async (path) => {
      const { server } = openApp(path)
      await screen.findAllByRole('heading')
      await new Promise((done) => setTimeout(done, 400))
      expect(document.body.textContent).not.toMatch(GONE)
      const asked = JSON.stringify((server as unknown as { calls?: unknown }).calls ?? '')
      expect(asked).not.toMatch(/api\/(?:work|skills|proposals|code|sources|abilities|quizzes|learned)/)
    },
  )

  it('protects the permissions in the section Security', async () => {
    openApp('/security')
    expect(await screen.findByRole('heading', { name: 'Permissions are locked' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Protect with a passphrase' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Journal' })).toBeInTheDocument()
  })

  it('finds no commands for them', async () => {
    const { user } = openApp()
    await user.keyboard('{Control>}k{/Control}')
    await user.type(await screen.findByRole('combobox'), 'creator')
    expect(screen.getAllByRole('option')).toHaveLength(1)
  })
})
