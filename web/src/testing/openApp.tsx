import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { setCreatorToken } from '../api/client'
import { routes } from '../app/routes'
import { useUi } from '../app/ui'
import { useActivity } from '../chat/activity'
import { useDrafts } from '../chat/drafts'
import { useSkillDrafts } from '../features/skills/drafts'
import { useLibrary } from '../chat/library'
import { useTalk } from '../chat/talk'
import { abilities } from '../state/abilities'
import { useAssistant } from '../state/assistant'
import { backups } from '../state/backups'
import { code, useRestart } from '../state/code'
import { creator } from '../state/creator'
import { pastSteps, tasks } from '../state/deeds'
import { desktop } from '../state/desktop'
import { handModel, useHands, useHandSettings } from '../state/hands'
import { useJournal } from '../state/journal'
import { learned, sources, useLearning } from '../state/learning'
import { memories } from '../state/memories'
import { permissions } from '../state/permissions'
import { proposals } from '../state/proposals'
import { quizzes, useQuizzing } from '../state/quizzes'
import { useServer } from '../state/server'
import { useSettings } from '../state/settings'
import { skills } from '../state/skills'
import { useSound } from '../state/sound'
import { bodies, layouts, useSpace } from '../state/space'
import { useTeaching } from '../state/teaching'
import { useTelemetry } from '../state/telemetry'
import { useVoice, voices } from '../state/voice'
import { stopSpeaking } from '../voice/speaker'
import { endVoice } from '../voice/talking'
import { waiting } from '../state/waiting'
import { useWork } from '../state/work'
import { fakeServer } from './fakeServer'

const stores = [
  useActivity, useAssistant, useDrafts, useJournal, useLearning, useLibrary, useQuizzing, useServer, useSettings, useSound, useTalk,
  useSkillDrafts, useTeaching, useTelemetry, useUi, useWork,
  abilities.use, backups.use, creator.use, learned.use, memories.use, pastSteps.use, permissions.use, quizzes.use, sources.use, tasks.use,
  bodies.use, code.use, desktop.use, handModel.use, layouts.use, useSpace, proposals.use, skills.use, useHands, useHandSettings, useRestart, useVoice, voices.use, waiting.use,
]

/** For tests: everything as on the first visit, in English. */
export function forgetEverything() {
  endVoice()
  stopSpeaking()
  for (const store of stores) {
    const { getInitialState, setState } = store as { getInitialState: () => object; setState: (state: object, all: true) => void }
    setState(getInitialState(), true)
  }
  setCreatorToken(null)
  useSettings.getState().update({ language: 'en' })
}

/** For tests: the whole application at one address, with a stand-in for the server. */
export function openApp(path = '/', handlers: Parameters<typeof fakeServer>[0] = {}) {
  const server = fakeServer(handlers)
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const user = userEvent.setup()
  render(<RouterProvider router={router} />)
  return { router, server, user, path: () => router.state.location.pathname }
}
