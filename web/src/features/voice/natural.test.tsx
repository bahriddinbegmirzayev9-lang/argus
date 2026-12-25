import { screen, waitFor } from '@testing-library/react'
import { expect, test } from 'vitest'
import type { VoiceInfo } from '../../api/client'
import en from '../../i18n/en'
import { json, voiceOf, voiceWith } from '../../testing/fakeServer'
import { openApp } from '../../testing/openApp'

const IRINA: VoiceInfo = voiceOf('natural/ru-irina', 'ru', {
  name: 'Irina', sounds: 'woman', natural: true, installed: false, size: 63_228_126, source: 'huggingface.co', license: 'MIT',
})
const GIRL: VoiceInfo = { ...IRINA, id: 'natural/uz-girl', language: 'uz', name: null, license: 'CC-BY-NC-4.0', installed: true }

test('a natural voice is fetched when the user asks, and says how far it is', async () => {
  let irina = IRINA
  const now = () => json(voiceWith({ voices: [GIRL, irina, voiceOf('simple/ru', 'ru')] }))
  const { user, server } = await openApp('/voice', {
    'GET voice': now,
    'POST voice/natural/ru-irina': () => {
      irina = { ...IRINA, installation: { model: IRINA.id, progress: 0.42, error: null } }
      return now()
    },
    'DELETE voice/natural/ru-irina': () => {
      irina = IRINA
      return now()
    },
  })
  expect(await screen.findByText(/Irina · 60.3.MB · huggingface.co$/)).toBeInTheDocument()
  expect(screen.getByText(new RegExp(`${en.voice.notForBusiness}$`))).toBeInTheDocument()
  // Only what is here can be chosen.
  expect(screen.queryByRole('option', { name: 'Irina' })).not.toBeInTheDocument()
  expect(server.calls.filter(({ method }) => method === 'POST')).toEqual([])

  await user.click(screen.getByRole('button', { name: `${en.voice.fetch}: Русский, irina` }))
  expect(await screen.findByRole('progressbar', { name: en.voice.fetching('Русский, irina') })).toHaveAttribute('aria-valuenow', '42')

  irina = { ...IRINA, installed: true }
  await waitFor(() => expect(screen.getByRole('option', { name: 'Irina' })).toBeInTheDocument(), { timeout: 3000 })
  await user.click(screen.getByRole('button', { name: en.voice.removeVoice('Русский, irina') }))
  expect(await screen.findByRole('button', { name: `${en.voice.fetch}: Русский, irina` })).toBeInTheDocument()
})

test('why a voice did not arrive is said', async () => {
  const failed = { ...IRINA, installation: { model: IRINA.id, progress: null, error: 'wrong_file' as const } }
  await openApp('/voice', { 'GET voice': () => json(voiceWith({ voices: [failed] })) })
  expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.wrong_file)
})
