import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import ObserverApp from './ObserverApp.tsx'
import ClientApp from './ClientApp.tsx'
import LandingPage from './LandingPage.tsx'
import ServerAddressGate from './ServerAddressGate.tsx'

// Three fully independent front doors, chosen by a URL param and nothing
// else -- no in-app toggle, no shared awareness between them. A
// participant on ClientApp has no way to discover ObserverApp exists (or
// vice versa), and neither knows LandingPage exists once they've landed.
//
//   (default / anything else) -> LandingPage (pick a room + join/observe)
//   ?view=client               -> ClientApp   (real participant)
//   ?view=observe              -> ObserverApp (read-only observer)
//
// Previously the bare/no-param URL landed directly on ObserverApp -- that
// silent default is gone now that there's an actual homepage. Any old
// bookmarked bare URL now lands on LandingPage instead; observing requires
// the explicit ?view=observe param (which LandingPage's "Watch Room"
// button sets for you).
const view = new URLSearchParams(window.location.search).get('view')
// eslint-disable-next-line react-refresh/only-export-components -- entry point, never itself hot-imported
const RootApp =
  view === 'client' ? ClientApp : view === 'observe' ? ObserverApp : LandingPage

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ServerAddressGate>
      <RootApp />
    </ServerAddressGate>
  </StrictMode>,
)

