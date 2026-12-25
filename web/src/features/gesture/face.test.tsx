import { screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import en from '../../i18n/en'
import { useHandSettings } from '../../state/hands'
import { json } from '../../testing/fakeServer'
import { openApp } from '../../testing/openApp'

const FILE = { name: 'face_landmarker.task', source: 'storage.googleapis.com', size: 3_758_596 }

test('the file for faces comes when the user asks, and faces are followed when the user says so', async () => {
  let installed = false
  const { user, server } = await openApp('/gesture', {
    'GET faces/model': () => json({ ...FILE, installed }),
    'POST faces/model': () => json({ ...FILE, installed: (installed = true) }),
    'DELETE faces/model': () => json({ ...FILE, installed: (installed = false) }),
  })
  expect(await screen.findByText(/face_landmarker\.task, 3\.6.MB, storage\.googleapis\.com/)).toBeInTheDocument()
  expect(server.calls.filter(({ method }) => method === 'POST')).toEqual([])
  await user.click(screen.getByRole('button', { name: en.face.get }))

  const follow = await screen.findByRole('switch', { name: en.face.on })
  expect(follow).not.toBeChecked()
  expect(screen.queryByRole('switch', { name: en.face.onlyLooking })).not.toBeInTheDocument()
  await user.click(follow)
  expect(screen.getByText(en.face.cameraOff)).toBeInTheDocument()
  await user.click(screen.getByRole('switch', { name: en.face.onlyLooking }))
  expect(useHandSettings.getState()).toMatchObject({ face: true, onlyLooking: true })

  await user.click(screen.getByRole('button', { name: en.face.remove }))
  expect(await screen.findByRole('button', { name: en.face.get })).toBeInTheDocument()
  expect(useHandSettings.getState().face).toBe(false)
})
