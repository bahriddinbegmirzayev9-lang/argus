import { createBrowserRouter, Navigate, Outlet, redirect, type LoaderFunctionArgs, type RouteObject } from 'react-router'
import { CommandCenter } from '../features/command-center/CommandCenter'
import { ComputerPage } from '../features/computer/Computer'
import { Conversations } from '../features/conversations/Conversations'
import { ChangePage } from '../features/creator/code/ChangePage'
import { CreatorPage } from '../features/creator/Creator'
import { GesturePage } from '../features/gesture/Gesture'
import { Frame } from '../features/learning/Frame'
import { Known } from '../features/learning/Known'
import { Learning } from '../features/learning/Learning'
import { Library } from '../features/learning/Library'
import { sourcePath } from '../features/learning/places'
import { SourcePage } from '../features/learning/SourcePage'
import { TestPage } from '../features/learning/TestPage'
import { Tests } from '../features/learning/Tests'
import { MemoryPage } from '../features/memory/Memory'
import { SecurityPage } from '../features/security/Security'
import { Settings } from '../features/settings/Settings'
import { SkillEditor } from '../features/skills/SkillEditor'
import { SkillPage } from '../features/skills/SkillPage'
import { SkillsPage } from '../features/skills/Skills'
import { SpatialPage } from '../features/spatial/Spatial'
import { Talk } from '../features/talk/Talk'
import { TasksPage } from '../features/tasks/Tasks'
import { Voice } from '../features/voice/Voice'
import { Crashed } from './Crashed'
import { pathOf } from './destinations'
import { hasExtras } from './extras'
import { Shell } from './Shell'

/** Where documents used to be. Links to them may still be in bookmarks. */
function moved({ request }: LoaderFunctionArgs) {
  if (!hasExtras()) return redirect('/')
  const search = new URL(request.url).searchParams
  const id = search.get('d')
  return redirect(id ? sourcePath(id, { p: Number(search.get('p')) || null }) : pathOf('learning'))
}

/** Pages that are not in every Argus. */
const Extras = () => (hasExtras() ? <Outlet /> : <Navigate to="/" replace />)

export const routes: RouteObject[] = [
  {
    path: '/',
    element: <Shell />,
    errorElement: <Crashed />,
    children: [
      // One element for both, so that a conversation can begin on the start page. They add nothing of their own.
      { element: <Talk />, children: [{ index: true, element: null }, { path: 'c/:id', element: null }] },
      { path: pathOf('conversations'), element: <Conversations /> },
      { path: pathOf('command'), element: <CommandCenter /> },
      { path: pathOf('tasks'), element: <TasksPage /> },
      { path: pathOf('memory'), element: <MemoryPage /> },
      {
        element: <Extras />,
        children: [
          {
            path: pathOf('skills'),
            children: [
              { index: true, element: <SkillsPage /> },
              { path: 'new', element: <SkillEditor /> },
              { path: ':id', element: <SkillPage /> },
              { path: ':id/edit', element: <SkillEditor /> },
            ],
          },
          {
            path: pathOf('learning'),
            element: <Learning />,
            children: [
              {
                element: <Frame />,
                children: [
                  { index: true, element: <Library /> },
                  { path: 'known', element: <Known /> },
                  { path: 'tests', element: <Tests /> },
                ],
              },
              { path: 'sources/:id', element: <SourcePage /> },
              { path: 'tests/:id', element: <TestPage /> },
            ],
          },
          { path: 'knowledge', loader: moved, HydrateFallback: () => null },
          { path: pathOf('creator'), element: <CreatorPage /> },
          { path: `${pathOf('creator')}/code/:id`, element: <ChangePage /> },
        ],
      },
      { path: pathOf('security'), element: <SecurityPage /> },
      { path: pathOf('computer'), element: <ComputerPage /> },
      { path: pathOf('spatial'), element: <SpatialPage /> },
      { path: pathOf('gesture'), element: <GesturePage /> },
      { path: pathOf('voice'), element: <Voice /> },
      { path: pathOf('settings'), element: <Settings /> },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
]

export const createRouter = () => createBrowserRouter(routes)
