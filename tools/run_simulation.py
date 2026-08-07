#!/usr/bin/env python3
"""
Single-file, end-to-end negotiation demo/mockup.

Boots the real server.py transport + agent.coordinator + real
agent.protocol vote logic against data/fixtures/scenario_team_dinner.json
in-process, opens one pywebview window per fixture participant plus one
observer "Room Overview" window, and waits for Enter in this console
before sending start_negotiation -- so the whole run is capturable start
to finish.

Votes/consensus are the REAL protocol output (agent.protocol.vote_for /
vote_for_venue, agent.coordinator's unmodified scoring) -- only the
per-vote "why" narration is pre-written text standing in for the on-device
NPU explanation agent/npu_reasoning.py would otherwise generate. Narration
is deliberately phrased as the agent speaking ON BEHALF OF its owner
("Alex's agent..."), never as the owner speaking in first person.

Usage (from repo root, after `npm run build` in convene-dashboard/):
    .venv/bin/python tools/run_simulation.py
"""

import asyncio
import logging
import os
import sys
import threading
import uuid
from pathlib import Path

import uvicorn
import webview
import websockets

REPO_ROOT = Path(__file__).resolve().parent.parent
os.chdir(REPO_ROOT)
sys.path.insert(0, str(REPO_ROOT))

HOST = "127.0.0.1"
PORT = 8000
FIXTURE_PATH = "data/fixtures/scenario_team_dinner.json"
ROOM_ID = f"sim-{uuid.uuid4().hex[:8]}"
HOST_CLIENT_ID = "_sim_host"

os.environ["CONVENE_COORDINATOR_HOST"] = HOST
os.environ["CONVENE_COORDINATOR_PORT"] = str(PORT)

logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")
log = logging.getLogger("simulation")

from agent import booking, protocol  # noqa: E402

# --- Canned narration (stands in for agent/npu_reasoning.py's on-device
# explanation) -- one third-person line per (device_id, candidate_id) for
# the time phase, and per (device_id, venue_id) for the venue phase. Never
# influences the real vote -- protocol.vote_for()/vote_for_venue() are
# called first and unmodified; these are appended purely as chat narration.
TIME_NARRATION = {
    ("device_001", "friday_1800"): "Alex's agent is fine with 6:00 -- leaves plenty of room before tonight's client call.",
    ("device_001", "friday_1830"): "Alex's agent likes 6:30 best -- comfortably wraps before the 7:30 client call.",
    ("device_001", "friday_1900"): "Alex's agent flags a conflict -- the 7:00 slot runs into Alex's client call.",
    ("device_001", "friday_1930"): "Alex's agent flags a conflict -- 7:30 is exactly when Alex's client call starts.",
    ("device_002", "friday_1800"): "Jordan's agent can't make 6:00 -- Jordan's still at the gym until 6:30.",
    ("device_002", "friday_1830"): "Jordan's agent is happy with 6:30 -- right as Jordan's gym session wraps up.",
    ("device_002", "friday_1900"): "Jordan's agent is fine with 7:00, though it's a slightly lower preference for Jordan.",
    ("device_002", "friday_1930"): "Jordan's agent can do 7:30, but Jordan would rather eat earlier.",
    ("device_003", "friday_1800"): "Sam's agent prefers 6:00 -- Sam likes to start early.",
    ("device_003", "friday_1830"): "Sam's agent is on board with 6:30 -- still comfortably ahead of Sam's family call.",
    ("device_003", "friday_1900"): "Sam's agent flags a conflict -- 7:00 runs into Sam's family call.",
    ("device_003", "friday_1930"): "Sam's agent flags a conflict -- 7:30 is when Sam's family call starts.",
}

VENUE_NARRATION = {
    ("device_001", "trattoria_milano"): "Alex's agent rates Trattoria Milano highly -- solid pick near the office.",
    ("device_001", "green_bowl"): "Alex's agent is neutral on Green Bowl -- a reasonable, if unremarkable, choice for Alex.",
    ("device_001", "burger_shack"): "Alex's agent isn't thrilled with Burger Shack -- lower on Alex's list.",
    ("device_002", "trattoria_milano"): "Jordan's agent loves Trattoria Milano -- great vegetarian options for Jordan.",
    ("device_002", "green_bowl"): "Jordan's agent likes Green Bowl too -- vegetarian-friendly, a safe second choice.",
    ("device_002", "burger_shack"): "Jordan's agent isn't keen on Burger Shack -- thin on vegetarian options for Jordan.",
    ("device_003", "trattoria_milano"): "Sam's agent is fine with Trattoria Milano -- a bit pricier than Sam would pick first.",
    ("device_003", "green_bowl"): "Sam's agent likes Green Bowl -- budget-friendly and near the office, right up Sam's alley.",
    ("device_003", "burger_shack"): "Sam's agent is okay with Burger Shack -- casual and budget-friendly for Sam.",
}

CLOSING_NARRATION = {
    "device_001": "Alex's agent confirms the plan works for Alex.",
    "device_002": "Jordan's agent confirms the plan works for Jordan.",
    "device_003": "Sam's agent confirms the plan works for Sam.",
}

DISPLAY_PARTICIPANTS = [
    {"display_id": "display_alex", "device_id": "device_001", "name": "Alex Chen"},
    {"display_id": "display_jordan", "device_id": "device_002", "name": "Jordan Rivera"},
    {"display_id": "display_sam", "device_id": "device_003", "name": "Sam Patel"},
]


async def _send_chat(ws, from_id: str, name: str, message: str) -> None:
    await ws.send(protocol.encode({
        "from": from_id, "to": None,
        "payload": {"name": name, "message": message},
    }))


async def run_sim_participant(device_id: str, name: str, fixture: dict, uri: str) -> dict:
    """Mirrors agent/participant.py's negotiation loop, but narrates with
    canned third-person text instead of a live NPU call."""
    log_p = logging.getLogger(device_id)
    me = protocol.own_participant(fixture, device_id)
    agent_name = f"{name}'s agent"

    async with websockets.connect(uri) as ws:
        log_p.info("connected")
        session_id = None
        results = {}
        while len(results) < 2:
            raw = await ws.recv()
            envelope = protocol.decode(raw)
            msg = envelope.get("payload") or {}
            msg_type = msg.get("type")
            if msg_type is None:
                continue

            session_id = msg.get("session_id") or session_id
            data = msg.get("data", {})
            phase = data.get("phase", "time")

            if msg_type == protocol.PROPOSE:
                candidate_id = data["candidate_id"]
                round_no = data["round"]

                if phase == "venue":
                    venue = protocol.venue_by_id(fixture, candidate_id)
                    vote = protocol.vote_for_venue(me, venue)
                    line = VENUE_NARRATION.get((device_id, candidate_id), f"{agent_name} weighs in on {venue['label']}.")
                    await _send_chat(ws, device_id, agent_name, line)
                    reply_payload = {
                        "device_id": device_id, "candidate_id": candidate_id,
                        "round": round_no, "phase": "venue", **vote,
                    }
                else:
                    candidate = protocol.candidate_by_id(fixture, candidate_id)
                    vote = protocol.vote_for(me, candidate)
                    line = TIME_NARRATION.get((device_id, candidate_id), f"{agent_name} weighs in on {candidate['label']}.")
                    await _send_chat(ws, device_id, agent_name, line)
                    reply_payload = {
                        "device_id": device_id, "candidate_id": candidate_id,
                        "round": round_no, **vote,
                    }

                reply = protocol.make_envelope(protocol.VOTE, device_id, session_id, reply_payload)
                await ws.send(protocol.encode(reply))

            elif msg_type == protocol.CONSENSUS:
                results[phase] = data
                if len(results) == 2:
                    await _send_chat(ws, device_id, agent_name, CLOSING_NARRATION[device_id])

        return results


async def _host_loop(ws, fixture: dict) -> None:
    """Single reader loop for the host connection -- auto-admits every
    pending client, and watches for the two real consensus envelopes
    (time, then venue -- same phase-key detection agent/test_negotiation.py
    uses) to run the real booking pipeline and announce it in the room.
    Combined into one loop (rather than two tasks each doing `async for
    raw in ws`) since a websocket connection has exactly one reader."""
    device_ids = [p["device_id"] for p in fixture["participants"]]
    results = {}
    async for raw in ws:
        envelope = protocol.decode(raw)

        control = envelope.get("control")
        if control and control.get("action") == "pending_joined":
            client_id = control.get("client_id")
            log.info("auto-admitting %s", client_id)
            await ws.send(protocol.encode({
                "from": HOST_CLIENT_ID, "to": None,
                "control": {"action": "admit", "client_id": client_id},
            }))
            continue

        msg = envelope.get("payload") or {}
        if msg.get("type") != protocol.CONSENSUS:
            continue
        data = msg.get("data", {})
        phase = data.get("phase", "time")
        results[phase] = data
        if len(results) == 2:
            draft = booking.build_reservation_draft(results["time"], results["venue"], device_ids)
            confirmed = booking.approve_reservation(draft)
            ics_path = booking.write_ics_file(confirmed, booking.default_ics_path(uuid.uuid4().hex))
            summary = (
                f"Reservation confirmed: {results['venue']['label']}, "
                f"{results['time']['label']} -- saved to {ics_path}"
            )
            log.info(summary)
            await _send_chat(ws, HOST_CLIENT_ID, "Convene", summary)
            return


async def _run_host_and_participants(fixture: dict, ready_event: threading.Event, start_event: asyncio.Event) -> None:
    base_uri = f"ws://{HOST}:{PORT}/ws/{ROOM_ID}"
    device_ids = [p["device_id"] for p in fixture["participants"]]

    async with websockets.connect(f"{base_uri}/{HOST_CLIENT_ID}") as host_ws:
        log.info("host connected, room=%s", ROOM_ID)
        ready_event.set()

        host_task = asyncio.create_task(_host_loop(host_ws, fixture))

        participant_tasks = [
            asyncio.create_task(run_sim_participant(d, p["name"], fixture, f"{base_uri}/{d}"))
            for d, p in zip(device_ids, fixture["participants"])
        ]

        await start_event.wait()
        await host_ws.send(protocol.encode({
            "from": HOST_CLIENT_ID, "to": None,
            "control": {"action": "start_negotiation"},
        }))

        await asyncio.gather(*participant_tasks)
        await host_task


def _wait_for_server(deadline_s: float = 15.0) -> None:
    import socket
    import time
    deadline = time.monotonic() + deadline_s
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.25)
            if probe.connect_ex((HOST, PORT)) == 0:
                return
        time.sleep(0.25)
    raise RuntimeError("server never came up")


def _background_main(ready_event: threading.Event, loop_box: dict, start_event_box: dict) -> None:
    """Runs on a background thread: owns the asyncio loop for the uvicorn
    server, the host connection, and all sim participants."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop_box["loop"] = loop

    fixture = protocol.load_fixture(FIXTURE_PATH)

    config = uvicorn.Config("server:app", host=HOST, port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    loop.create_task(server.serve())

    start_event = asyncio.Event()
    start_event_box["event"] = start_event

    def _launch_after_server_up():
        _wait_for_server()
        loop.create_task(_run_host_and_participants(fixture, ready_event, start_event))

    threading.Thread(target=_launch_after_server_up, daemon=True).start()

    loop.run_forever()


def _enter_key_gate(loop_box: dict, start_event_box: dict, ready_event: threading.Event) -> None:
    ready_event.wait(timeout=20)
    input("\nAll windows are up. Press Enter to start negotiation...\n")
    loop = loop_box["loop"]
    start_event = start_event_box["event"]
    asyncio.run_coroutine_threadsafe(_set_event(start_event), loop)


async def _set_event(event: asyncio.Event) -> None:
    event.set()


def main() -> None:
    dist_dir = REPO_ROOT / "convene-dashboard" / "dist"
    if not dist_dir.is_dir():
        print(
            "convene-dashboard/dist not found -- run `npm run build` in "
            "convene-dashboard/ first, then re-run this script.",
            file=sys.stderr,
        )
        sys.exit(1)

    ready_event = threading.Event()
    loop_box: dict = {}
    start_event_box: dict = {}

    bg_thread = threading.Thread(
        target=_background_main, args=(ready_event, loop_box, start_event_box), daemon=True,
    )
    bg_thread.start()

    base_url = f"http://{HOST}:{PORT}/"
    positions = [(0, 0), (760, 0), (0, 480), (760, 480)]

    windows = []
    for (dx, dy), p in zip(positions, DISPLAY_PARTICIPANTS):
        url = f"{base_url}?view=client&room={ROOM_ID}&id={p['display_id']}&name={p['name'].replace(' ', '%20')}"
        windows.append(webview.create_window(p["name"], url, width=760, height=480, x=dx, y=dy))

    dx, dy = positions[3]
    overview_url = f"{base_url}?view=observe&room={ROOM_ID}&id=sim-overview"
    windows.append(webview.create_window("Room Overview", overview_url, width=760, height=480, x=dx, y=dy))

    gate_thread = threading.Thread(
        target=_enter_key_gate, args=(loop_box, start_event_box, ready_event), daemon=True,
    )
    gate_thread.start()

    _wait_for_server()
    webview.start()


if __name__ == "__main__":
    main()
