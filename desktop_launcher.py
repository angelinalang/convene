"""
Desktop entry point for the packaged Convene.exe (see docs/PACKAGING.md).

Not used for normal development -- `uvicorn server:app --reload` is still
the dev workflow (docs/DEPLOYMENT.md's "Local development" section). This
script exists only so PyInstaller has a single, GUI-friendly thing to run:
start the transport bound to every interface (so a phone on the same LAN can
reach it, per DEPLOYMENT.md Route 1), print the LAN address the host should
share, and open a native window onto the local dashboard -- all with one
double-click, no terminal required.
"""

import socket
import threading
import time

import uvicorn
import webview

# A literal `import server` (not the string "server:app" passed to
# uvicorn.run below) so PyInstaller's static import-graph analysis actually
# discovers and bundles server.py -- uvicorn.run("server:app", ...) resolves
# the string via importlib at runtime, which PyInstaller can't see, so the
# frozen build never included server.py and failed with "could not import
# the module 'server'" the first time this shipped. Passing the already-
# imported `app` object instead sidesteps the string-resolution path
# entirely.
import server as _server

HOST = "0.0.0.0"
PORT = 8000


def _lan_ip() -> str | None:
    """Best-effort LAN IP for display only (never used for binding).

    Opens a UDP socket to a public address without sending any packet --
    the OS routing table picks the outbound interface, which is enough
    to read back this machine's LAN-facing address. Falls back to None
    (rather than "127.0.0.1", which would mislead the host into sharing
    an address that only means "this device" to whoever they send it to)
    if there's no live network path.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def _wait_until_listening() -> None:
    """Poll the local port instead of a fixed sleep -- uvicorn's own
    startup time varies with machine load, and a fixed delay would either
    race it on a fast machine or waste time on a slow one. Runs on the
    main thread before webview.start(), so the window is only created
    once the server can actually answer its first request."""
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.25)
            if probe.connect_ex(("127.0.0.1", PORT)) == 0:
                return
        time.sleep(0.25)


def main() -> None:
    lan_ip = _lan_ip()
    print("=" * 60)
    print("Convene is starting...")
    print(f"  This device:  http://127.0.0.1:{PORT}/")
    if lan_ip:
        print(f"  Share with others on this WiFi: http://{lan_ip}:{PORT}/")
    else:
        print("  Could not detect a LAN address -- other devices on this")
        print("  network may need to find this machine's IP manually.")
    print("=" * 60)

    # uvicorn moves to a background thread -- webview.start() below needs
    # the main thread for its own GUI loop (a hard pywebview requirement on
    # Windows), so unlike the old browser-based launcher, uvicorn can no
    # longer be the main-thread blocking call.
    # log_config=None: PyInstaller-frozen uvicorn can't find its packaged
    # default logging YAML/dict config path reliably; None just uses
    # logging as already configured by server.py's own basicConfig call.
    server_thread = threading.Thread(
        target=uvicorn.run,
        kwargs={"app": _server.app, "host": HOST, "port": PORT, "log_config": None},
        daemon=True,
    )
    server_thread.start()

    _wait_until_listening()

    # A real native window (WebView2/Edge Chromium on Windows) instead of a
    # system-browser tab -- closing it ends webview.start() below, the
    # process exits, and the daemon uvicorn thread dies with it.
    webview.create_window("Convene", f"http://127.0.0.1:{PORT}/")
    webview.start()


if __name__ == "__main__":
    main()
