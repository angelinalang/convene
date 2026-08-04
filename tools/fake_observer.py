#!/usr/bin/env python3
"""
Manual test harness: a bare observer client.

Connects to server.py as a read-only observer and prints every mirrored
envelope it receives. Meant to be run alongside tools/fake_participants.py
to confirm the observer sees all participant traffic (direct, broadcast,
and error frames) without ever being able to send anything itself.

Usage (from repo root, with server.py already running):

    .venv/bin/python tools/fake_observer.py
"""

import asyncio
import json
import sys

import websockets

HOST = "localhost:8000"
ROOM = "demo-room"
OBSERVER_ID = "dashboard-test"


async def main():
    uri = f"ws://{HOST}/observe/{ROOM}/{OBSERVER_ID}"
    async with websockets.connect(uri) as ws:
        print(f"[observer:{OBSERVER_ID}] attached to room '{ROOM}'")
        try:
            async for raw in ws:
                data = json.loads(raw)
                print(f"[observer:{OBSERVER_ID}] mirrored: {data}")
        except websockets.exceptions.ConnectionClosed:
            print(f"[observer:{OBSERVER_ID}] connection closed")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
