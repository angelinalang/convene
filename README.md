# Convene
End product for the Snapdragon Hackathon.

# APPLICATION DESCRIPTION
Convene is an AI driven platform where agents, acting on behalf of users come together to negotiate for an opportunity for human connection, whether that is joining one another for dinner or a coffee.

# TEAM MEMBERS
- Angelina Lang - angelinalang@ou.edu
- Samhitha Harish - hsksamhitha@gmail.com
- Mohammed Aaqel Shaik Abdul Mazeed - mshai4@uic.edu
- Sanket Patel - sanketp@bdx.edu
- Nishitha Khasnavis - nishitha.khasnavis@gmail.com

# SETUP INSTRUCTIONS / DEPENDENCIES

Requires Python 3.11+ and Node 18+.

```bash
# Python deps (transport + agents)
pip install -r requirements.txt

# Dashboard deps + build (server.py serves the built dashboard directly)
cd convene-dashboard
npm install
npm run build
cd ..
```

`npm run build` must be re-run after any change under `convene-dashboard/src`
— `server.py` serves whatever is currently in `convene-dashboard/dist`, not
the source files.

# RUN AND USAGE INSTRUCTIONS

## Quick start (single machine)

```bash
python3 -m uvicorn server:app --reload --port 8000
```

Open `http://localhost:8000/` in a browser. Pick a room from the landing
page — the first person to connect to a room becomes its host and
automatically gets a coordinator agent negotiating on
`data/fixtures/scenario_team_dinner.json` (Alex/Jordan/Sam planning a team
dinner). As the host, admit anyone waiting in the pending queue, then click
**Start Negotiation** to watch the agents converge on a time and venue, and
approve the resulting reservation.

## Multi-device (phone + laptop, or a public demo)

See **`docs/DEPLOYMENT.md`** for the two supported routes:
- **Route 1 — Laptop-as-server**: bind `uvicorn` to `0.0.0.0`, open the
  laptop's LAN IP from any device on the same WiFi.
- **Route 2 — Cloud-hosted**: deploy `server.py` + the built dashboard to
  any small host (Fly.io, Railway, Render, a VM behind a reverse proxy) for
  access from any network over `wss://`.

## Packaged desktop app (.exe) and mobile app (.apk)

See **`docs/PACKAGING.md`** for how `Convene.exe` (a self-contained Windows
PyInstaller bundle with its own native `pywebview` window) and
`Convene-debug.apk` (a Capacitor WebView wrapper around the same dashboard)
are built, along with the toolchain caveats specific to each (ARM64 Windows,
corporate TLS-interception proxies, WSL2/aapt2 architecture limits, etc.).

## Other docs

- **`docs/PROTOCOL.md`** / **`docs/CONTRACTS.md`** — the negotiation wire
  protocol and message/data shapes agents exchange.
- **`docs/DEMO.md`** — the scripted demo scenario and stage beats.
- **`docs/ROADMAP.md`** / **`docs/STATUS.md`** — project scope and current
  progress.

## Running the automated integration test

```bash
python -m agent.test_negotiation
```

Runs the real coordinator + all 3 fixture participants against `server.py`'s
actual WebSocket transport and asserts the negotiation converges on the
fixture's expected winner (time and venue), that the privacy boundary holds
(no raw calendar/preference data ever crosses the wire), and that the
booking pipeline produces a correct `.ics` file.
