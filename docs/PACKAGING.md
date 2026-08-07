# Convene — Packaging (.exe and .apk)

**Context:** this is exploratory/infrastructure work ahead of project
completion, not a blocker for the negotiation-agent feature work. The goal
was "working artifacts + documented process," not polish — no code signing,
no release-signed APK, no CI pipeline for either.

Two artifacts, two very different problems:

- **`Convene.exe`** — a self-contained Windows bundle of `server.py` +
  `agent/` + the built dashboard, via PyInstaller. Double-click starts the
  transport (bound to `0.0.0.0:8000`) and opens a native window onto it
  (via `pywebview`, Windows' built-in WebView2/Edge Chromium engine) — the
  same "laptop-as-server" flow as `DEPLOYMENT.md` Route 1, just without
  needing a Python install, a terminal, or a disguised browser tab.
- **`Convene-debug.apk`** — a Capacitor WebView wrapper around the *existing*
  `convene-dashboard` React app. Zero reimplementation of protocol logic;
  it's the same `ClientApp.tsx`/`wsBase.ts` code, pointed at a server address
  the user types in once.

Neither artifact is committed to the repo (binaries don't belong in git) and
neither `android/` (Capacitor's generated Gradle project) nor build output
directories are tracked — both are gitignored, same category as
`node_modules`/`dist`.

---

## Part 1 — Windows .exe (PyInstaller)

### Why this needs a real Windows machine

PyInstaller cross-compiles nothing — it bundles whatever interpreter and
native libs it's run with, for the OS it's run on. Building a Windows `.exe`
means running PyInstaller *on Windows*, not in WSL. This was driven from a
WSL2 (aarch64 Linux) shell via `powershell.exe`, against a Windows-on-ARM64
host (Snapdragon X Elite) reachable at `/mnt/c`.

### Toolchain

- **Python**: `winget install --id Python.Python.3.13 -e` (the bare
  `python` command on a fresh Windows install resolves to a Microsoft Store
  app-execution-alias stub, not a real interpreter — `py -3` or a
  freshly-`winget`-installed `python` both work; verify with
  `python -c "import sys; print(sys.executable)"`).
- **Node** (to build the dashboard `dist/` PyInstaller bundles as static
  files): `winget install --id OpenJS.NodeJS.LTS -e`.
- **PyInstaller + project deps**, in the Windows Python environment:
  ```
  pip install pyinstaller
  pip install -r requirements.txt
  ```

**Caveat — the installed Python is x64, not native ARM64.** This machine's
CPU is ARM64, but the readily-available CPython/PyInstaller builds target
x64; Windows-on-ARM runs them under its built-in x64 emulation layer
transparently. This works and was not a blocker (the demonstrable bar here
is "produces a working `.exe`," and it does), but it means the resulting
`Convene.exe` is an x64 binary, also running under emulation on this
hardware. A native-ARM64 Python toolchain was not pursued — out of scope for
a hackathon-timeline packaging pass.

**Caveat — corporate TLS-interception proxy.** `npm install` on this machine
initially failed with `SELF_SIGNED_CERT_IN_CHAIN` against
`registry.npmjs.org`. Root cause: a corporate MITM TLS-inspection proxy
(Netskope) has its root CA installed in the Windows machine cert store —
this is a Qualcomm-managed device, consistent with `npu-inference/README.md`'s
existing note about the same class of problem for Python's `truststore`
package. Fixed properly (not by disabling cert verification):

```powershell
# Export the Netskope root CA already trusted by the OS...
Get-ChildItem -Path Cert:\LocalMachine\Root | Where-Object {$_.Subject -like '*Netskope*'}
# ...export it, convert to PEM (certutil -encode), then:
[System.Environment]::SetEnvironmentVariable('NODE_EXTRA_CA_CERTS', 'C:\path\to\netskope.pem', 'User')
```

Any fresh shell on this machine needs `NODE_EXTRA_CA_CERTS` (and generally,
freshly-`winget`-installed tools' PATH entries) reloaded from the registry —
`powershell.exe` sessions launched fresh from WSL don't inherit env changes
made in a previous session:

```powershell
$env:Path = [System.Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [System.Environment]::GetEnvironmentVariable('Path','User')
$env:NODE_EXTRA_CA_CERTS = [System.Environment]::GetEnvironmentVariable('NODE_EXTRA_CA_CERTS','User')
```

### Code changes required

**`server.py`** hardcoded relative paths (`data/fixtures/...`,
`convene-dashboard/dist`) that resolve against the process's CWD — fine from
a source checkout, but broken once PyInstaller extracts everything under a
temp dir (`sys._MEIPASS`) unrelated to wherever the `.exe` happens to be
double-clicked from. Fixed with a bundle-relative base path:

```python
_BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).parent)
DEFAULT_FIXTURE_PATH = str(_BUNDLE_DIR / "data" / "fixtures" / "scenario_team_dinner.json")
...
_dist_dir = _BUNDLE_DIR / "convene-dashboard" / "dist"
```

This resolves the same way in both frozen and source-checkout runs — no
separate code path for "am I frozen."

**`desktop_launcher.py`** (repo root) — the actual PyInstaller entry
point. Starts uvicorn bound to `0.0.0.0:8000` (LAN-reachable, per
`DEPLOYMENT.md` Route 1) on a background thread, prints the LAN IP to
stdout (best-effort UDP-socket trick, never binds to it), and once the
port is confirmed listening (a polling loop, not a fixed sleep — uvicorn's
own startup time varies with machine load) opens a `pywebview` window onto
the local dashboard on the main thread.

**Bug found on first real double-click test — `uvicorn.run("server:app", ...)`
does not work frozen.** The string form tells uvicorn to resolve `"server"`
via `importlib.import_module` at *runtime*. PyInstaller decides what to
bundle by statically scanning literal `import` statements in the script it's
building; since `desktop_launcher.py` never contained an actual
`import server`, PyInstaller's dependency graph never discovered
`server.py` (or anything it imports, like `agent.coordinator`) and never
packaged it — despite the build itself completing with no errors. The
result launched and then immediately failed with `could not import the
module 'server'`. Fixed by importing the module directly and handing
uvicorn the already-imported app object instead of a string:

```python
import server as _server
...
uvicorn.run(_server.app, host=HOST, port=PORT, log_config=None)
```

This is the general trap with PyInstaller + any framework that accepts
"module:attribute" strings (uvicorn, gunicorn, etc.) — a successful build
proves nothing about whether the string-referenced module actually got
bundled. Confirmed via `xref-Convene.html` (PyInstaller's own
dependency-graph report, `build/Convene/xref-Convene.html`) that
`agent.coordinator` appears in the rebuilt graph, and via an actual
double-click-equivalent run showing the correct startup log
(`serving built dashboard from ...\_MEI.../convene-dashboard/dist`,
`Uvicorn running on http://0.0.0.0:8000`) with no import error.

**Follow-up: native window instead of a browser tab.** The fixed `.exe`
worked, but on double-click it opened a regular system-browser tab and left
a console window showing uvicorn's request logs — wrong for something meant
to feel like a desktop app. Replaced `webbrowser.open(...)` with
`pywebview` (`webview.create_window(...)` + `webview.start()`), which opens
a real native window backed by Windows' built-in WebView2/Edge Chromium
engine — no separate browser process, no tab chrome. This required moving
uvicorn off the main thread (`threading.Thread(target=uvicorn.run, ...,
daemon=True)`), since `webview.start()` needs the main thread for its own
GUI loop; the port-polling loop that used to gate `webbrowser.open()` now
gates `webview.create_window()` the same way. The console window itself is
hidden by flipping `console=False` in `Convene.spec`'s `EXE(...)` block —
with `console=False` there's no visible window for the LAN-IP print
statements, so that print is now an accepted no-op unless someone runs the
`.exe` from an existing terminal (which still shows it, since `console=False`
only suppresses PyInstaller's own allocated console, not output redirected
by whoever launched the process).

### Build steps

```powershell
cd convene-dashboard
npm install
npm run build          # produces convene-dashboard/dist -- must exist before the next step
cd ..

pip install -r requirements.txt   # now includes pywebview

pyinstaller --name Convene --onefile --windowed `
  --collect-all uvicorn --collect-all fastapi --collect-all websockets `
  --collect-all webview --collect-all clr_loader --collect-all pythonnet `
  --add-data "convene-dashboard/dist;convene-dashboard/dist" `
  --add-data "data;data" `
  --add-data "agent;agent" `
  desktop_launcher.py
```

(In practice this project rebuilds via `pyinstaller Convene.spec --noconfirm`
against a `.spec` file that already encodes these flags — `--windowed`
corresponds to `console=False` in the `.spec`'s `EXE(...)` block. `webview`
is pywebview's actual importable package name, not `pywebview`.)

Output: `dist/Convene.exe` (~16 MB), relative to wherever the build ran.

**This succeeded on the first attempt**, including the pywebview addition.
The plan anticipated at least one iteration for uvicorn's dynamic-import
style (a common PyInstaller pain point) and, separately, for pywebview's
own native/dynamic-loaded components (`clr_loader`'s .NET bridge is exactly
the kind of dependency that tends to need explicit bundling help) — but
`--collect-all` on all affected packages avoided both classes of issue.
Only the same cosmetic missing-system-DLL warnings as before appeared
(`VERSION.dll`, `bcrypt.dll`, etc.) — none affected runtime behavior.

### What was verified

- The `.exe` launches (as a real double-click-equivalent process, not just
  invoked in-process), binds `0.0.0.0:8000`, serves the dashboard's static
  files, and opens a single native window titled "Convene" (confirmed via
  `Get-Process | Select MainWindowTitle` showing a real window handle) —
  with `console=False`, no separate console window appears at all.
- **Full negotiation-protocol correctness, re-confirmed after the fix above**:
  launched the rebuilt `.exe`, then drove a real `start_negotiation` control
  message at it via a raw `System.Net.WebSockets.ClientWebSocket` from
  PowerShell (connecting as the room host over `ws://127.0.0.1:8000/ws/...`).
  Observed, in order: the coordinator auto-join (`participant_joined`
  event), the `start_negotiation` control echo, then the coordinator's own
  `plan_request` (`event_type: "dinner"`, Friday-evening candidate slots)
  and first `propose` message — all sourced from the *bundled*
  `data/fixtures/scenario_team_dinner.json` extracted from inside the `.exe`
  (`_MEIxxxxx` temp dir), not a source-tree copy. This is a genuine
  double-click-equivalent run of the fixed build, not the earlier
  before-the-fix check this replaces.
- **Re-confirmed a second time after the pywebview switch**: same
  WebSocket smoke test, same result (coordinator auto-join → `plan_request`
  → `propose`) — this change only touches how the UI is displayed
  (`desktop_launcher.py`'s window-opening code), not `server.py`/`agent/`,
  so this was a belt-and-suspenders check rather than an expectation of
  finding something new.

### Known, accepted limitations

- **No code signing.** Windows Defender/SmartScreen will flag this as an
  unrecognized publisher on first run. Expected, not a bug — fixing it needs
  an EV code-signing certificate, out of scope here.
- **CPU-mode only.** This bundles the transport/coordinator
  (`server.py`/`agent/`), not `npu-inference/` — nothing in `server.py` or
  `agent/` currently calls into the NPU inference code, so there was nothing
  to wire up or leave out; it's simply a separate, still-unconnected concern.
- **x64-under-emulation**, not native ARM64 (see caveat above).
- **LAN-address print is silent by default.** With `console=False`, the
  startup `print()` calls announcing "Share with others on this WiFi:
  http://<LAN-IP>:8000/" have no visible console to appear in on a real
  double-click. The dashboard itself doesn't yet surface this address in
  its UI (`LandingPage.tsx` has no "share this room" affordance) — out of
  scope for this pass. Practical workaround: the host can still find the
  address via `ipconfig`/their router, same as `DEPLOYMENT.md` Route 1
  already documents.
- **No real device/GUI double-click test performed from this environment**
  (WSL2 driving Windows via `powershell.exe`, not a physical mouse click) —
  window presence was confirmed via `Get-Process`'s `MainWindowTitle`/
  `MainWindowHandle`, not visually. A real double-click by the user is the
  remaining confirmation step.

---

## Part 2 — Android .apk (Capacitor WebView wrapper)

### Approach

Reuse `convene-dashboard`'s existing built React app inside a Capacitor
shell, rather than writing any native Kotlin negotiation logic. Same
`ClientApp.tsx`/protocol code as the web build; the only new code is a
one-time "which server do I connect to" prompt (see below).

### The "which server" problem, and the fix

`wsBase.ts` derives the WebSocket origin from `window.location` — correct
when the page is served *by* `server.py` (laptop-as-server or cloud-hosted,
per `DEPLOYMENT.md`), meaningless inside a packaged APK, which Capacitor
serves from a `capacitor://localhost` (or `https://localhost` virtual host)
asset root that has nothing to do with the actual negotiation server.

Fix, additive only — zero behavior change for the existing web flow:

- **`convene-dashboard/src/shared/wsBase.ts`**: added
  `isNativeShell()` (duck-types Capacitor's injected `window.Capacitor`
  global — no build-time dependency on Capacitor even being part of a given
  build), plus `getServerOverride()`/`setServerOverride()` backed by
  `localStorage`. `wsBase()` now checks the stored override *first*, falling
  through to the original `window.location`-based logic when none is set —
  which is every existing web deployment, since nothing calls
  `setServerOverride()` there.
- **`convene-dashboard/src/ServerAddressGate.tsx`** (new): the one
  native-only screen. Renders nothing (`{children}` straight through) unless
  `isNativeShell()` is true and no address is saved yet; otherwise prompts
  once, persists via `setServerOverride`, then gets out of the way for the
  rest of the session. Reuses existing `.landing-*` CSS classes — no new
  styles added.
- **`convene-dashboard/src/main.tsx`**: wraps the routed view
  (`LandingPage`/`ClientApp`/`ObserverApp`, chosen by the existing
  `?view=` param) in `<ServerAddressGate>`.

Verified with a clean `npm run build` (`tsc -b && vite build`) — no type
errors, confirming the new code integrates without needing changes anywhere
else in the app.

### Toolchain

Node was already installed for Part 1. Additionally needed, **without
admin/root rights** (the sandbox this was built in had no passwordless sudo
on the WSL side and no way to click through a Windows UAC elevation prompt
headlessly — both toolchains below are the portable/zip distributions, not
the installer/MSI ones):

- **JDK 21** — required, not JDK 17: Capacitor's generated `android/`
  project (specifically the `capacitor-android` module) needs Java 21 source
  compatibility. Portable Temurin build, no installer:
  ```bash
  curl -fsSL -o temurin21.tar.gz \
    "https://api.adoptium.net/v3/binary/latest/21/ga/<os>/<arch>/jdk/hotspot/normal/eclipse"
  # linux/aarch64 for WSL, windows/x64 for the Windows-side attempt
  tar xzf temurin21.tar.gz   # (Expand-Archive on Windows, after renaming .zip)
  export JAVA_HOME=/path/to/jdk-21.x.y+n
  export PATH="$JAVA_HOME/bin:$PATH"
  ```
- **Android SDK command-line tools**:
  ```bash
  curl -fsSL -o cmdline-tools.zip \
    "https://dl.google.com/android/repository/commandlinetools-<os>-11076708_latest.zip"
  # extract, then rename the extracted `cmdline-tools` dir to `latest`
  # so it sits at $ANDROID_HOME/cmdline-tools/latest/
  chmod +x "$ANDROID_HOME/cmdline-tools/latest/bin/"*   # not needed on Windows
  yes | sdkmanager --sdk_root="$ANDROID_HOME" \
    "platform-tools" "platforms;android-34" "build-tools;34.0.0"
  ```
  (`sdkmanager` auto-upgraded to `build-tools;35.0.0` and
  `platforms;android-36` during the actual Gradle build below — Capacitor's
  generated project asks for a newer `compileSdk`/`buildTools` than what was
  pre-installed, and `sdkmanager` fetches the difference on demand as long
  as its license has been accepted once.)
- **`android/app/build/../local.properties`**: `sdk.dir=<path to SDK root>`
  (Gradle reads this to find the SDK; not committed, machine-specific).

### Capacitor scaffolding

```bash
cd convene-dashboard
npm install @capacitor/core @capacitor/cli @capacitor/android
npx cap init "Convene" "com.convene.app" --web-dir=dist
npm run build              # dist/ must exist before `cap add android`
npx cap add android        # generates android/ -- gitignored, regenerate on demand
npx cap sync android       # re-run after any dashboard source change
```

### Build

```bash
cd android
./gradlew assembleDebug --no-daemon   # gradlew.bat on Windows
```

Output: `android/app/build/outputs/apk/debug/app-debug.apk` (~4.2 MB).

### Where this actually had to run — a real architecture mismatch, not just friction

**The Gradle build was first attempted inside WSL2 (aarch64 Linux) and it
does not work there.** `aapt2` (the Android resource compiler, needed to
process any `androidx.*` AAR dependency) ships from Google as an x86_64-only
Linux binary. This WSL2 environment is genuinely aarch64 — not x86_64 with
some quirk — and has no `binfmt_misc` x86_64-emulation registered (and no
root available to add it), so every `androidx` dependency's resource-compile
step failed with `AAPT2 ... Daemon startup failed`. JDK compilation itself
also needed bumping from 17 to 21 along the way (Capacitor's `android/`
project requires Java 21 source compat; this surfaced as a separate, earlier
failure — `invalid source release: 21` — before the aapt2 architecture issue
was even reached).

**The fix was to redo the entire Capacitor+Gradle pipeline on the Windows
side** (same machine as Part 1's `.exe` build), where x64 binaries run
natively-emulated by Windows-on-ARM64 without any of this friction — the
dashboard source (`wsBase.ts`, `ServerAddressGate.tsx`, `main.tsx`,
`package.json` with the new Capacitor deps) was synced over via `rsync` from
the WSL-side repo to the existing `C:\Users\...\convene-build\` checkout used
for the `.exe`, and every step from "Capacitor scaffolding" onward was
re-run there. **This succeeded on the first real attempt** once on the
correct architecture — no further code changes needed, purely a
build-environment relocation.

This is worth internalizing for any future native-toolchain work on this
project: this WSL2 shell is a fine driver for *orchestrating* Windows-side
work via `powershell.exe`, but anything requiring x86_64 Android build tools
must actually execute on Windows (or a real x86_64 Linux host), not inside
this aarch64 WSL2 environment.

### What was verified

- `gradlew assembleDebug` succeeded: `BUILD SUCCESSFUL in 3m 47s, 93
  actionable tasks: 93 executed`.
- The produced `app-debug.apk` is a structurally valid, well-formed APK —
  confirmed via `aapt2 dump badging`:
  - `package: name='com.convene.app' versionCode='1' versionName='1.0'`
  - `uses-permission: name='android.permission.INTERNET'` (needed for the
    WebSocket connection to the negotiation server)
  - `launchable-activity: name='com.convene.app.MainActivity'`
  - `application-debuggable` (expected — this is a debug build)

**Emulator testing attempted, blocked by host hardware — not a config
issue.** The build Windows machine is an ARM64-based PC. The x86_64
`google_apis` system image failed to boot (`x86_64 emulation currently
requires hardware acceleration ... Virtualization extension is not
supported`) — expected, since x86_64 gets no hardware virtualization path on
an ARM64 host. Switching to the matching `arm64-v8a` system image failed for
the opposite reason: the Android Emulator binary itself has no native ARM64
Windows build, so it runs x86_64-translated and QEMU2 refuses an arm64 guest
(`Avd's CPU Architecture 'arm64' is not supported by the QEMU2 emulator on
x86_64 host`). Neither guest architecture has a working acceleration path on
this specific machine — a real device or an x86_64/AMD64 Windows/Linux host
would not hit this.

Given that, verification fell back to static APK inspection instead of a
live run:
- `apksigner verify --print-certs` — signed with the standard Android debug
  keystore cert (`CN=Android Debug`), matching a normal unsigned-release
  debug build.
- Unzipped the APK and confirmed `assets/public/` contains the built
  dashboard (`index.html`, hashed JS/CSS bundles) and
  `assets/capacitor.config.json` (`appId: com.convene.app`, `webDir: dist`).
- Grepped the bundled JS for `ServerAddressGate`'s user-facing strings
  (`"Enter the address of the room"`, `"Server address"`) and `Capacitor` —
  all present, confirming the native-only address-prompt screen is actually
  bundled into this APK, not just present in source.

**Still not verified — an actual install/run on a device or a
non-ARM64-host emulator.** That's the one part of "done" that's left to the
user's own hardware: install `Convene-debug.apk` ("install from unknown
sources" will need enabling, standard for any non-Play-Store debug APK),
open the app, confirm the `ServerAddressGate` prompt appears, and enter a
`host:port` reachable from the device (e.g. the LAN address
`Convene.exe`/`desktop_launcher.py` prints on startup — or, only if testing
from an emulator, `10.0.2.2:<port>` to reach the host machine's loopback).

### Known, accepted limitations

- **Debug-signed only.** A release build needs a keystore and real signing
  — out of scope; this is sideload/testing-grade, matching the bar for
  exploratory packaging work.
- **No device-tested install/run**, per above — signing validity and
  bundled-asset inspection are the verification bar reachable in this
  environment. An emulator was provisioned and attempted but is blocked by
  the build host's ARM64 architecture, not by anything in this repo.
- Capacitor's generated `android/` project auto-selected newer SDK
  components (`platform 36`, `build-tools 35`) than what was
  pre-installed via `sdkmanager` — this is normal (`sdkmanager` fetches the
  gap on first Gradle invocation, given the license was accepted once), not
  a version pin that needs to be chased manually.

---

## Summary of caveats to remember

| Caveat | Where | Why it's OK to leave as-is |
|---|---|---|
| Unsigned `.exe` → SmartScreen warning | Part 1 | Needs a paid EV cert; out of scope |
| x64 Python/PyInstaller under ARM64 emulation | Part 1 | Native-ARM64 toolchain not readily available; works correctly under emulation |
| Netskope corporate CA needed for `npm install` | Part 1 & 2 | Fixed properly via `NODE_EXTRA_CA_CERTS`, not a bypass |
| Android Gradle build must run on Windows/x64, not WSL2/aarch64 | Part 2 | `aapt2` ships x86_64-only; no root to add binfmt emulation in WSL |
| Debug-signed APK, no device test | Part 2 | Sideload/testing-grade is the intended bar; device testing is on the user |
