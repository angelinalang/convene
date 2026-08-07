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
export function wsBase(): { protocol: "ws" | "wss"; host: string } {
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