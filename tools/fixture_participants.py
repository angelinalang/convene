#!/usr/bin/env python3
"""
Manual test harness for server.py's transport layer, using Nishi's real
demo fixture (data/fixtures/scenario_team_dinner.json) instead of
placeholder names.

Each fixture participant (Alex/device_001, Jordan/device_002, Sam/device_003)
connects to server.py as a real participant, using its device_id as the
client_id -- matching the naming in docs/CONTRACTS.md. Each one derives its
own availability against the fixture's candidate slots LOCALLY (the same
overlap rule Nishi's evals/run_scenario.py uses), then broadcasts only the
derived `available` map + `time_scores` to the room -- never its raw
`calendar.busy_blocks`. That's the same on-device privacy boundary
CONTRACTS.md/PROTOCOL.md describe, just exercised over the real transport
instead of computed offline in one process.

This script is transport-layer testing, not a negotiation engine: it does
not score candidates or decide a winner (that's Nishi's eval / Sanket's
future agent). It just gives fake_participants.py-style traffic real,
demo-relevant content to carry, so you can watch it in the dashboard.

Usage (from repo root, with server.py already running separately):

    .venv/bin/python tools/fixture_participants.py
    .venv/bin/python tools/fixture_participants.py --fixture data/fixtures/scenario_team_dinner.json
    .venv/bin/python tools/fixture_participants.py --room demo-room

Requires: websockets (already in .venv)
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

import websockets

HOST = "localhost:8000"
DEFAULT_FIXTURE = "data/fixtures/scenario_team_dinner.json"
DEFAULT_ROOM = "demo-room"


def time_to_minutes(t: str) -> int:
    h, m = map(int, t.split(":"))
    return h * 60 + m


def derive_available(participant: dict, candidates: list[dict]) -> dict[str, bool]:
    """Mirrors evals/run_scenario.py's is_available(): strict overlap test,
    boundary touches are not conflicts. Runs against only this
    participant's own busy_blocks -- nothing else ever sees them."""
    available: dict[str, bool] = {}

    for candidate in candidates:
        candidate_day = datetime.strptime(candidate["date"], "%Y-%m-%d").strftime("%A").lower()
        cand_start = time_to_minutes(candidate["start_time"])
        cand_end = time_to_minutes(candidate["end_time"])

        conflict = False
        for block in participant["calendar"]["busy_blocks"]:
            if block["day"].lower() != candidate_day:
                continue
            if time_to_minutes(block["start"]) < cand_end and time_to_minutes(block["end"]) > cand_start:
                conflict = True
                break

        available[candidate["id"]] = not conflict

    return available


def envelope(sender: str, to: str | None, payload: dict) -> str:
    return json.dumps({"from": sender, "to": to, "payload": payload})


async def run_fixture_participant(host: str, room: str, participant: dict, candidates: list[dict]):
    """Connect as one fixture participant, broadcast its derived
    availability + preferences once, then listen for a bit."""
    client_id = participant["device_id"]
    uri = f"ws://{host}/ws/{room}/{client_id}"

    available = derive_available(participant, candidates)
    time_scores = participant["preferences"]["time_scores"]

    payload = {
        "name": participant["name"],
        "role": participant.get("role"),
        "available": available,
        "time_scores": time_scores,
        # NOTE: no calendar / busy_blocks here -- that's the whole point.
    }

    async with websockets.connect(uri) as ws:
        print(f"[{client_id} / {participant['name']}] connected")

        async def listen():
            try:
                async for raw in ws:
                    data = json.loads(raw)
                    print(f"[{client_id} / {participant['name']}] received: {data}")
            except websockets.exceptions.ConnectionClosed:
                print(f"[{client_id} / {participant['name']}] connection closed")

        listener_task = asyncio.create_task(listen())

        await asyncio.sleep(1.0)  # let everyone finish connecting first
        print(f"[{client_id} / {participant['name']}] broadcasting availability: {available}")
        await ws.send(envelope(client_id, None, payload))

        await asyncio.sleep(3.0)  # stay connected to observe others' broadcasts
        listener_task.cancel()


async def main():
    parser = argparse.ArgumentParser(
        description="Drive server.py traffic using Nishi's demo fixture participants."
    )
    parser.add_argument("--fixture", default=DEFAULT_FIXTURE, help="Path to fixture JSON")
    parser.add_argument("--room", default=DEFAULT_ROOM, help="Room id to connect into")
    parser.add_argument("--host", default=HOST, help="server.py host:port")
    args = parser.parse_args()

    fixture_path = Path(args.fixture)
    if not fixture_path.exists():
        print(f"Error: fixture not found: {fixture_path}", file=sys.stderr)
        sys.exit(1)

    with open(fixture_path, "r", encoding="utf-8") as f:
        fixture = json.load(f)

    participants = fixture["participants"]
    candidates = fixture["candidates"]

    print(f"Loaded fixture: {fixture['scenario']['name']} ({len(participants)} participants)")

    await asyncio.gather(
        *(
            run_fixture_participant(args.host, args.room, participant, candidates)
            for participant in participants
        )
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
