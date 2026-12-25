import '@fontsource-variable/onest/wght.css'
import '@fontsource-variable/martian-mono/wdth.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'
import { createRouter } from './app/routes'
import './design/tokens.css'
import './design/base.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={createRouter()} />
  </StrictMode>,
)
