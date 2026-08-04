import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import ObserverApp from './ObserverApp.tsx'
import ClientApp from './ClientApp.tsx'

// Two fully independent front doors onto the same room, chosen by a URL
// param and nothing else -- no in-app toggle, no shared awareness. A
// participant on ClientApp has no way to discover ObserverApp exists.
//
//   (default / anything else) -> ObserverApp  (third-party observer)
//   ?view=client              -> ClientApp    (real participant)
const view = new URLSearchParams(window.location.search).get('view')
// eslint-disable-next-line react-refresh/only-export-components -- entry point, never itself hot-imported
const RootApp = view === 'client' ? ClientApp : ObserverApp

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RootApp />
  </StrictMode>,
)
