// Derives the WebSocket origin the dashboard should connect its
// transport traffic to.
//
// Historically this was a hardcoded `"localhost:8000"` -- fine when
// everything ran on one machine, but broken the moment a second device
// (a phone, say) needs to reach the same room over a network. The fix
// isn't "hardcode a different address" -- it's deriving the transport
// origin from wherever the PAGE ITSELF was loaded from, so the exact
// same build works unmodified whether it's opened from:
//
//   - a laptop's own LAN IP (server.py bound to 0.0.0.0, dashboard
//     served from the same FastAPI app via StaticFiles -- see
//     server.py's module docstring) -- "laptop-as-server" route.
//   - a public cloud domain (server.py + the built dashboard deployed
//     together to any small host) -- "cloud-hosted" route.
//
// In both cases the page and the websocket API share one origin, so
// defaulting to `window.location` is correct with zero configuration.
//
// The one case that genuinely needs an override is local *development*
// with Vite's dev server (`npm run dev`, port 5173) pointed at a
// separately-running `uvicorn` process (port 8000) -- different ports on
// the same origin. `VITE_WS_PORT` (see convene-dashboard/.env.development)
// covers that without leaking into production builds, since Vite only
// applies `.env.development` in dev mode.
//
// A SECOND override case, added for the packaged Android app
// (docs/PACKAGING.md): a Capacitor-wrapped build loads its assets from
// `capacitor://localhost` (or an `https://localhost` virtual host,
// depending on WebView version) -- that's a fixed asset-loading address,
// not the phone's actual negotiation server. There, `window.location`
// tells you nothing useful, so the app instead asks the user once for a
// real `http(s)://host:port` address (see `ServerAddressGate` in
// `main.tsx`) and persists it in `localStorage`. `serverOverride()` below
// is that persisted value; `wsBase()` prefers it over `window.location`
// whenever one is stored, which happens on native shells and nowhere
// else -- the existing web flow (laptop-as-server, cloud-hosted) never
// has one set, so its behavior is completely unchanged.
const SERVER_OVERRIDE_KEY = "convene_server_address";

export function isNativeShell(): boolean {
  // Capacitor injects a global `Capacitor` object into the page at
  // runtime; `isNativePlatform()` is false in a plain desktop/mobile
  // browser (including one that happens to load the same build) and
  // true only inside the wrapped app. No Capacitor packages are
  // installed as a *dependency* of this check -- it's a duck-typed probe
  // so this file has zero build-time coupling to whether Capacitor is
  // even part of a given build.
  const w = window as unknown as { Capacitor?: { isNativePlatform?: () => boolean } };
  return Boolean(w.Capacitor?.isNativePlatform?.());
}

export function getServerOverride(): string | null {
  return localStorage.getItem(SERVER_OVERRIDE_KEY);
}

export function setServerOverride(address: string): void {
  localStorage.setItem(SERVER_OVERRIDE_KEY, address);
}

function parsedOverride(): { protocol: "ws" | "wss"; host: string } | null {
  const raw = getServerOverride();
  if (!raw) return null;
  try {
    const url = new URL(raw);
    const protocol = url.protocol === "https:" ? "wss" : "ws";
    return { protocol, host: url.host };
  } catch {
    return null;
  }
}

export function wsBase(): { protocol: "ws" | "wss"; host: string } {
  const override = parsedOverride();
  if (override) return override;

  const envHost = import.meta.env.VITE_WS_HOST as string | undefined;
  const envPort = import.meta.env.VITE_WS_PORT as string | undefined;

  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  const host = envHost || window.location.hostname;

  // If an explicit host override is given, don't also inherit the
  // page's port -- the override is assumed to be a full, correct
  // host (and optionally its own port would be part of VITE_WS_HOST).
  const port = envPort ?? (envHost ? "" : window.location.port);

  return { protocol, host: port ? `${host}:${port}` : host };
}

// Convenience: the full `ws://host:port` / `wss://host:port` prefix,
// ready to have a path appended (`${wsOrigin()}/ws/${roomId}/${clientId}`).
export function wsOrigin(): string {
  const { protocol, host } = wsBase();
  return `${protocol}://${host}`;
}