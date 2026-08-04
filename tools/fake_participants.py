#!/usr/bin/env python3
"""
Manual test harness for server.py's transport layer.

Spins up a handful of fake "participant" websocket connections against a
running server.py, and drives scripted traffic between them so you can
watch the routing (direct / broadcast / error) live in the dashboard's
observer view.

This script only exercises the transport (routing by `to`). It knows
nothing about negotiation, availability, or consensus -- `payload` here
is arbitrary text, on purpose, to demonstrate the bus is protocol-agnostic.

Usage (from repo root, with server.py already running separately):

    .venv/bin/python tools/fake_participants.py

Requires: websockets (already in .venv)
"""

import asyncio
import json
import sys

import websockets

HOST = "localhost:8000"
ROOM = "demo-room"

PARTICIPANTS = ["alice", "bob", "charlie"]


def envelope(sender: str, to: str | None, payload: dict) -> str:
    return json.dumps({"from": sender, "to": to, "payload": payload})


async def run_participant(client_id: str, script: list[tuple[float, str | None, dict]]):
    """Connect as one participant and play through a scripted list of
    (delay_seconds, to, payload) sends, while printing anything received."""
    uri = f"ws://{HOST}/ws/{ROOM}/{client_id}"

    async with websockets.connect(uri) as ws:
        print(f"[{client_id}] connected")

        async def listen():
            try:
                async for raw in ws:
                    data = json.loads(raw)
                    print(f"[{client_id}] received: {data}")
            except websockets.exceptions.ConnectionClosed:
                print(f"[{client_id}] connection closed")

        listener_task = asyncio.create_task(listen())

        for delay, to, payload in script:
            await asyncio.sleep(delay)
            msg = envelope(client_id, to, payload)
            print(f"[{client_id}] sending -> {to or 'everyone'}: {payload}")
            await ws.send(msg)

        # Stay connected a bit longer to receive replies/broadcasts.
        await asyncio.sleep(3)
        listener_task.cancel()


async def main():
    # A small scripted scenario exercising all three routing paths:
    #   1. alice broadcasts to the room (everyone else gets it)
    #   2. bob replies directly to alice (direct delivery)
    #   3. charlie tries to message someone who doesn't exist (error frame)
    #   4. bob broadcasts after alice/charlie have left is NOT tested here,
    #      but room_empty can be triggered by running this with only one
    #      participant script active -- see comments below.

    alice_script = [
        (1.0, None, {"note": "hello room, this is alice"}),
    ]
    bob_script = [
        (2.0, "alice", {"note": "hey alice, bob here, direct reply"}),
    ]
    charlie_script = [
        (2.5, "nonexistent_client", {"note": "this should bounce back as an error"}),
        (3.0, None, {"note": "charlie broadcasting to whoever is left"}),
    ]

    await asyncio.gather(
        run_participant("alice", alice_script),
        run_participant("bob", bob_script),
        run_participant("charlie", charlie_script),
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
