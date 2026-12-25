import { screen, waitFor, within } from '@testing-library/react'
import type { Abilities } from '../../api/client'
import en from '../../i18n/en'
import { abilitiesWith, json } from '../../testing/fakeServer'
import { forgetEverything, openApp } from '../../testing/openApp'

beforeEach(forgetEverything)
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

const words = en.learning.abilities

/** The library, with a server that remembers what was chosen. */
async function openLibrary(values: Partial<Abilities> = {}, handlers: Parameters<typeof openApp>[1] = {}) {
  let able = abilitiesWith(values)
  const change = (next: Partial<Abilities>) => (able = { ...able, ...next })
  const app = openApp('/learning', { 'GET abilities': () => json(able), ...handlers })
  const panel = (await screen.findByRole('heading', { name: en.learning.canRead })).closest('section')!
  await waitFor(() => expect(panel).toHaveTextContent(words.recordings))
  const item = (name: string) => within(panel).getByText(name).closest('li')!
  const sent = () => app.server.calls.filter((call) => call.method !== 'GET').map(({ method, path, body }) => ({ method, path, body }))
  return { ...app, panel, item, sent, change }
}

describe('what Argus can read', () => {
  it('says which models do it, and leaves what is missing hollow', async () => {
    const { item } = await openLibrary()
    for (const name of [words.documents, words.web, words.code, words.own, words.recordings, words.youtube]) {
      expect(item(name)).toHaveAttribute('data-ready')
    }
    expect(item(words.pictures)).toHaveTextContent(words.seenBy('Seeing'))
    expect(item(words.meaning)).not.toHaveAttribute('data-ready')
  })

  it('claims nothing that this computer lacks', async () => {
    const { item, panel } = await openLibrary({ apart: false, scans: false, sight: [], videos: false, speech: [], speech_now: { uz: null, ru: null, en: null }, meaning: null })
    for (const [name, why] of [
      [words.pictures, words.nobodySees], [words.recordings, words.nobodyHears], [words.youtube, words.noYoutube], [words.meaning, words.noOllama],
    ] as const) {
      expect(item(name)).not.toHaveAttribute('data-ready')
      expect(item(name)).toHaveTextContent(why)
    }
    expect(item(words.pictures)).toHaveTextContent(words.noScans)
    expect(panel).toHaveTextContent(words.unprotected)
  })

  it('lets the user choose who writes down each language', async () => {
    const { user, sent, change } = await openLibrary({}, {
      'PUT abilities/speech': ({ body }) => json(change({ speech_policy: body as Abilities['speech_policy'], speech_now: { uz: 'uz-medium', ru: 'small', en: 'small' } })),
    })
    const choice = screen.getByRole('combobox', { name: 'Oʻzbekcha' })
    expect(choice).toHaveValue('uz-small')
    // Where there is only one, there is nothing to choose.
    expect(screen.queryByRole('combobox', { name: 'Русский' })).not.toBeInTheDocument()
    await user.selectOptions(choice, 'uz-medium')
    await waitFor(() => expect(choice).toHaveValue('uz-medium'))
    expect(sent()).toEqual([{ method: 'PUT', path: 'abilities/speech', body: { uz: 'uz-medium', ru: null, en: null } }])
  })
})

describe('finding by meaning', () => {
  const MODEL = abilitiesWith().meaning!
  const FETCH = /^Fetch the model, 593\.1\sMB$/

  it('fetches a model only when the user says so, who knows its name, origin and size', async () => {
    const { user, item, sent, change } = await openLibrary({}, {
      'POST abilities/meaning': () => json(change({ installation: { model: MODEL.id, progress: null, error: null } }), 202),
      'DELETE abilities/meaning': () => json(change({ installation: null })),
    })
    const meaning = item(words.meaning)
    expect(meaning).toHaveTextContent(words.meaningHint)
    expect(meaning).toHaveTextContent(words.from('embeddinggemma:300m', 'ollama.com'))
    expect(sent()).toEqual([])
    await user.click(within(meaning).getByRole('button', { name: FETCH }))
    const progress = await within(meaning).findByRole('progressbar', { name: words.fetching })
    expect(progress).not.toHaveAttribute('aria-valuenow')
    change({ installation: { model: MODEL.id, progress: 0.424, error: null } })
    await waitFor(() => expect(progress).toHaveAttribute('aria-valuenow', '42'), { timeout: 3000 })
    await user.click(within(meaning).getByRole('button', { name: words.stop }))
    expect(await within(meaning).findByRole('button', { name: FETCH })).toBeEnabled()
    expect(sent().map(({ method }) => method)).toEqual(['POST', 'DELETE'])
  })

  it('says why it did not work, and can be tried again', async () => {
    const { item } = await openLibrary({ installation: { model: MODEL.id, progress: 0.8, error: 'disk_full' } })
    expect(within(item(words.meaning)).getByRole('alert')).toHaveTextContent(en.errors.disk_full)
    expect(within(item(words.meaning)).getByRole('button', { name: FETCH })).toBeEnabled()
  })

  it('tells how far it has come with the library', async () => {
    const { item, change } = await openLibrary({ meaning: { ...MODEL, installed: true }, meant: 300 })
    expect(item(words.meaning)).toHaveAttribute('data-ready')
    expect(item(words.meaning)).toHaveTextContent(words.prepared(MODEL.id, '300', '1,200'))
    change({ meant: 1200 })
    await waitFor(() => expect(item(words.meaning)).toHaveTextContent(words.allPrepared(MODEL.id)), { timeout: 3000 })
  })
})
