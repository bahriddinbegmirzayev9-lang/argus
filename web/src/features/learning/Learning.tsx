import { useEffect } from 'react'
import { createPortal } from 'react-dom'
import { Outlet, useLocation, useNavigate } from 'react-router'
import { pathOf } from '../../app/destinations'
import { say } from '../../app/ui'
import { useT } from '../../i18n'
import { learned, sources } from '../../state/learning'
import { quizzes } from '../../state/quizzes'
import { bring, useTeaching } from '../../state/teaching'
import composer from '../talk/Composer.module.css'
import { useFileDrop } from '../talk/useFileDrop'
import { AddDialog } from './AddDialog'

/** Everything in the Learning Center has this around it: its data, and a place to drop files. */
export function Learning() {
  const t = useT()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  sources.useLoaded()
  learned.useLoaded()
  quizzes.useLoaded()
  const { brought, accepted } = useTeaching()
  // A question that was left without an answer does not wait for the next visit.
  useEffect(
    () => () => {
      if (!window.location.pathname.startsWith(pathOf('learning'))) bring([])
    },
    [],
  )
  const holding = useFileDrop((files, folders) => {
    if (folders > 0) say(t.chat.folders)
    if (files.length > 0) bring(files.map((file) => ({ file })))
  })
  const begun = () => {
    accepted?.()
    // There it can be seen how it goes on.
    if (pathname !== pathOf('learning')) void navigate(pathOf('learning'))
  }
  return (
    <>
      <Outlet />
      <AddDialog lessons={brought} onBegun={begun} onClose={() => bring([])} />
      {holding &&
        createPortal(
          <div className={composer.drop} aria-hidden="true">
            <p>{t.learning.drop}</p>
          </div>,
          document.body,
        )}
    </>
  )
}
