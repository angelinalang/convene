# Convene — Deployment & Multi-Device Access

**Context:** the demo requirement is two physical devices (a laptop and a
phone). This doc covers what changed to make that possible, and the two
concrete ways to run it.

---

## What changed, and why

Two independent problems, previously conflated:

1. **Network reachability.** `server.py` used to bind to loopback only,
   and the dashboard hardcoded `ws://localhost:8000` as its transport
   address. A phone can't reach "localhost" on someone else's laptop —
   that word means "this device" to whichever device is asking.
2. **Zero user-intervention ("walk away").** The negotiation coordinator
   (`agent/coordinator.py`) used to be a script a human had to manually
   launch per room, typing the room code in by hand. That's real
   intervention, independent of whether the transport was reachable.

Both are now fixed, and the fixes are independent of each other:

- **`convene-dashboard/src/shared/wsBase.ts`** derives the websocket
  origin from `window.location` instead of a hardcoded host. The same
  build now works unmodified whether the page was loaded from the
  laptop's own address, a phone on the LAN, or a public domain — because
  the transport and the dashboard are always served from one origin (see
  the static-file mount below).
- **`server.py`** now auto-launches `agent/coordinator.py` as soon as a
  room's host connects (`_ensure_coordinator_running`), instead of
  waiting for someone to run it from a terminal. The coordinator still
  connects and sits idle until the host clicks "Start Negotiation" (the
  existing `start_negotiation` control gate, untouched) — it's the
  *launching*, not the negotiation logic, that's now automatic.
- **`server.py`** also mounts the dashboard's built static files
  (`convene-dashboard/dist`) at `/`, so one process serves both the page
  and the websocket API on one origin/port. This is what makes
  `wsBase.ts`'s zero-config default correct.

**Privacy note:** none of this changes what crosses the wire. The
coordinator still never sees raw calendar data (`agent/protocol.py`'s
`vote_for`/`is_available` still run entirely on each participant's own
device) — "cloud" here means the *relay and coordinator*, never the
per-person fixture data.

**Scope note:** which scenario a room negotiates (the fixture file) is
not yet host-selectable — every auto-launched coordinator uses
`data/fixtures/scenario_team_dinner.json` by default. Override with the
`CONVENE_COORDINATOR_HOST`/`CONVENE_COORDINATOR_PORT` env vars only if
this server's own address needs to be something other than
`127.0.0.1:8000` for the coordinator's own outbound connection to reach
it (see Route 1 below).

---

## Route 1 — Laptop-as-server (LAN only, no internet dependency)

Both devices must be on the same network (venue WiFi, or a phone
hotspot). No TLS needed. This is the safe fallback: it has zero external
dependency, matching the "demo safe mode" instinct already in
`ROADMAP.md`.

```bash
# 1. Build the dashboard once (or after any frontend change):
cd convene-dashboard
npm install
npm run build
cd ..

# 2. Find this machine's LAN IP (varies by OS):
#    macOS/Linux: ipconfig getifaddr en0   (or: ip addr)
#    Windows:     ipconfig

# 3. Run the server bound to all interfaces, not just loopback:
python3 -m uvicorn server:app --host 0.0.0.0 --port 8000
```

Then, on the laptop AND the phone (same WiFi), open:

```
http://<laptop-LAN-IP>:8000/
```

That's the whole dashboard — landing page, Create/Join Room, everything
— served from the same address the transport is on. `wsBase.ts` picks up
that address automatically; nothing to configure.

**Known risk (already flagged in `ROADMAP.md`):** some venue networks
enable client/AP isolation, which blocks devices from reaching each
other even on the same WiFi. Test this ahead of time on the actual venue
network if possible; if it fails, either use a personal hotspot instead,
or fall back to Route 2.

---

## Route 2 — Cloud-hosted (works from any network, needs internet)

Deploy `server.py` (with the dashboard built into `convene-dashboard/dist`
alongside it) to any small host that keeps WebSocket connections alive
and gives you a stable public address with TLS. Any of Fly.io, Railway,
Render, or a small VM behind a reverse proxy (Caddy/nginx with
Let's Encrypt) work — this repo doesn't lock you into one.

```bash
# 1. Build the dashboard (same as Route 1):
cd convene-dashboard && npm install && npm run build && cd ..

# 2. Ship the whole repo (server.py, agent/, data/, and
#    convene-dashboard/dist) to your chosen host, and start:
python3 -m uvicorn server:app --host 0.0.0.0 --port 8000
#    (most PaaS set $PORT for you -- adjust accordingly, e.g.
#    `--port ${PORT:-8000}`)
```

Then open `https://<your-domain>/` from either device, on any network.
`wsBase.ts` detects the page was served over HTTPS and automatically
uses `wss://` for the transport — no separate configuration.

**TLS is required here**, unlike Route 1: browsers refuse to open a
plain `ws://` connection from a page loaded over `https://`. Most PaaS
providers terminate TLS for you at the edge for free; if you're running
your own VM, put a reverse proxy in front of `uvicorn` rather than
trying to TLS-terminate in Python directly.

**Room state is in-memory** (`rooms: dict[str, Room]` in `server.py`) —
this is fine for a single-process deploy (all a hackathon demo needs),
but don't put this behind a multi-instance/auto-scaling setup without
adding shared state first; a room's participants could otherwise land on
different instances that don't know about each other.

---

## Local development (neither route — for iterating on the code)

Run the transport and the dashboard's dev server separately, as before:

```bash
# Terminal 1:
python3 -m uvicorn server:app --reload --port 8000

# Terminal 2:
cd convene-dashboard
npm run dev
```

`convene-dashboard/.env.development` sets `VITE_WS_PORT=8000` so
`wsBase.ts` knows to reach the separately-running transport on a
different port than Vite's own dev server (5173) — this file is dev-only
and has no effect on a production build.

---

## Choosing which route to actually run live

Since the code changes are shared between both routes, you're not
paying twice for hedging: build once, then decide at demo time based on
a pre-checked venue WiFi test. Route 2 is the one that actually
demonstrates "cloud, zero-intervention" live; Route 1 is the guaranteed
fallback if the venue's network doesn't cooperate.