import { act, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { describe, expect, it } from 'vitest'
import { openApp } from '../testing/openApp'
import { DESTINATIONS } from './destinations'

/** What needs real layout and colours is looked at in a browser instead. */
const NEEDS_A_BROWSER = ['color-contrast', 'target-size', 'scrollable-region-focusable']

describe('every section', () => {
  it.each(DESTINATIONS.map((s) => s.path))('can be used without seeing or pointing: %s', async (path) => {
    openApp(path)
    await screen.findByRole('main')
    await waitFor(() => expect(document.querySelector('[aria-busy="true"]')).not.toBeInTheDocument())
    await act(() => new Promise((done) => setTimeout(done, 20)))
    const { violations } = await axe.run(document, {
      rules: Object.fromEntries(NEEDS_A_BROWSER.map((rule) => [rule, { enabled: false }])),
    })
    const found = violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html.slice(0, 160)).slice(0, 3).join(' | ')}`)
    expect(found).toEqual([])
  })
})
