import { useState } from "react";
import "./App.css";
import { isNativeShell, getServerOverride, setServerOverride } from "./shared/wsBase";

// Only relevant inside the packaged Android app (docs/PACKAGING.md) --
// see shared/wsBase.ts's docstring for why. A Capacitor WebView has no
// meaningful `window.location` to derive a server address from, so this
// is the one native-only screen: ask once, remember it, then get out of
// the way. On the web this component renders nothing and every existing
// route (LandingPage, ClientApp, ObserverApp) behaves exactly as before.
function ServerAddressGate({ children }: { children: React.ReactNode }) {
  const [address, setAddress] = useState(getServerOverride() ?? "");
  const [saved, setSaved] = useState(() => Boolean(getServerOverride()));

  if (!isNativeShell() || saved) {
    return <>{children}</>;
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = address.trim();
    if (!trimmed) return;
    // Accept "192.168.1.23:8000" as well as a full "http://..." address --
    // whoever's reading this off the host's dashboard (see
    // desktop_launcher.py's printed LAN address) shouldn't have to think
    // about the scheme.
    const withScheme = /^https?:\/\//.test(trimmed) ? trimmed : `http://${trimmed}`;
    setServerOverride(withScheme);
    setSaved(true);
  }

  return (
    <section id="center" className="landing">
      <div className="landing-brand">
        <h1 className="landing-wordmark">Convene</h1>
        <p className="landing-tagline">
          Enter the address of the room you're joining.
        </p>
      </div>
      <div className="landing-cards">
        <form className="landing-card" onSubmit={handleSubmit}>
          <h2 className="landing-card-title">Server address</h2>
          <p className="landing-card-sub">
            Ask the host for the address shown on their screen, e.g.
            192.168.1.23:8000.
          </p>
          <label className="landing-field">
            <span>Address</span>
            <input
              type="text"
              placeholder="192.168.1.23:8000"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              autoComplete="off"
              autoCapitalize="off"
              autoCorrect="off"
            />
          </label>
          <button type="submit" className="landing-cta" disabled={!address.trim()}>
            Continue
          </button>
        </form>
      </div>
    </section>
  );
}

export default ServerAddressGate;
