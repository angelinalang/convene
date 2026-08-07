"""
Integration test: runs the coordinator + all 3 fixture participants against
the real server.py WebSocket transport (not the offline scorer) and asserts
the live negotiation reproduces the fixture's expected_winner.

Usage (from repo root, with the venv active):
    python -m agent.test_negotiation
"""

import asyncio
import json
import os
import sys
import tempfile

import uvicorn
import websockets

HOST = "127.0.0.1"
PORT = 8123
FIXTURE = "data/fixtures/scenario_team_dinner.json"
# server.py routes per-room (/ws/{room_id}/{client_id}); the wire protocol
# itself has no concept of rooms, so any fixed id works here.
ROOM_ID = "demo-room"

# server.py's auto-launched coordinator connects back into this same server
# over a loopback websocket (see server.py's "Auto-launched coordinator"
# section); it defaults to port 8000, so it must be told this test's actual
# port before server.py is imported/started, or its self-connection is
# refused.
os.environ["CONVENE_COORDINATOR_HOST"] = HOST
os.environ["CONVENE_COORDINATOR_PORT"] = str(PORT)

from agent import booking, participant, protocol  # noqa: E402


async def _wait_for_server(uri: str, attempts: int = 50):
    for _ in range(attempts):
        try:
            async with websockets.connect(uri):
                return
        except OSError:
            await asyncio.sleep(0.1)
    raise RuntimeError("server.py never came up")


class _WireSpy:
    """Wraps a participant's send so we can inspect every payload that
    actually crossed the socket, for the privacy-boundary assertion."""

    def __init__(self):
        self.sent_payloads = []


async def run():
    config = uvicorn.Config("server:app", host=HOST, port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    server_task = asyncio.create_task(server.serve())

    base_uri = f"ws://{HOST}:{PORT}/ws/{ROOM_ID}"
    # Probe a throwaway room, not ROOM_ID: connecting/disconnecting a client
    # into a room is enough to make it that room's host, which now
    # auto-launches a coordinator (see server.py). Probing ROOM_ID itself
    # would race that spurious launch/cancel against the real flow below.
    await _wait_for_server(f"ws://{HOST}:{PORT}/ws/_healthcheck_room/_healthcheck")

    fixture = protocol.load_fixture(FIXTURE)
    device_ids = [p["device_id"] for p in fixture["participants"]]

    # Patch websockets.WebSocketClientProtocol.send is overkill; instead spy
    # by wrapping protocol.encode so we can inspect every envelope a
    # participant actually puts on the wire.
    seen_votes = []
    orig_encode = protocol.encode

    def spying_encode(envelope):
        # protocol.make_envelope now nests {type, session_id, data} inside
        # `payload`, to conform to server.py's `{from, to, payload}` wire
        # contract -- read from there instead of the envelope's top level.
        msg = envelope["payload"]
        if msg["type"] == protocol.VOTE:
            seen_votes.append(msg["data"])
        return orig_encode(envelope)

    protocol.encode = spying_encode
    try:
        # server.py now auto-launches agent/coordinator.py itself the moment
        # a room's host connects (see server.py's "Auto-launched coordinator"
        # section) -- this test drives that same host-admission flow a real
        # dashboard host would, rather than launching the coordinator
        # directly, so it stays honest to how the merged system actually
        # runs. `_test_host` is not one of the fixture's 3 voting devices;
        # it only exists to become the room's host, admit the real
        # participants out of the pending queue, and send the green light.
        async with websockets.connect(f"{base_uri}/_test_host") as host_ws:
            participant_tasks = [
                asyncio.create_task(participant.run_participant(d, FIXTURE, f"{base_uri}/{d}"))
                for d in device_ids
            ]
            await asyncio.sleep(0.3)  # let participants land in the pending queue

            for device_id in device_ids:
                await host_ws.send(json.dumps({
                    "from": "_test_host", "to": None,
                    "control": {"action": "admit", "client_id": device_id},
                }))
            await host_ws.send(json.dumps({
                "from": "_test_host", "to": None,
                "control": {"action": "start_negotiation"},
            }))

            results = await asyncio.gather(*participant_tasks)
    finally:
        protocol.encode = orig_encode
        server.should_exit = True
        await server_task

    time_consensus = results[0]["time"]
    venue_consensus = results[0]["venue"]

    expected = fixture["expected_winner"]
    assert time_consensus["winner"] == expected["candidate_id"], time_consensus
    assert time_consensus["consensus_type"] == "unanimous", time_consensus
    assert time_consensus["final_score"] == expected["final_score"], time_consensus
    print(f"PASS: live negotiation converged on {time_consensus['winner']} "
          f"(final_score={time_consensus['final_score']}, consensus_type={time_consensus['consensus_type']})")

    assert venue_consensus["winner"] == "trattoria_milano", venue_consensus
    assert venue_consensus["consensus_type"] == "highest_preference", venue_consensus
    assert venue_consensus["preference_score"] == 8.67, venue_consensus
    print(f"PASS: venue negotiation converged on {venue_consensus['winner']} "
          f"(preference_score={venue_consensus['preference_score']}, "
          f"consensus_type={venue_consensus['consensus_type']})")

    for vote in seen_votes:
        assert "busy_blocks" not in vote, f"privacy boundary violated: {vote}"
        assert "time_scores" not in vote, f"privacy boundary violated (full map leaked): {vote}"
        assert "venue_scores" not in vote, f"privacy boundary violated (full map leaked): {vote}"
        assert "budget" not in vote and "location" not in vote and "dietary" not in vote, \
            f"privacy boundary violated (qualitative preference leaked): {vote}"
        if vote.get("phase") == "venue":
            assert set(vote.keys()) == {"device_id", "candidate_id", "round", "phase", "preference_score"}, vote
        else:
            assert set(vote.keys()) == {"device_id", "candidate_id", "round", "decision", "time_score"}, vote
    print(f"PASS: privacy boundary held across {len(seen_votes)} votes on the wire "
          f"(no busy_blocks / full time_scores or venue_scores map ever sent)")

    device_ids_for_booking = [p["device_id"] for p in fixture["participants"]]
    draft = booking.build_reservation_draft(time_consensus, venue_consensus, device_ids_for_booking)
    assert draft["status"] == "draft", draft
    confirmed = booking.approve_reservation(draft)
    assert confirmed["status"] == "confirmed", confirmed
    with tempfile.TemporaryDirectory() as tmp_dir:
        ics_path = booking.write_ics_file(confirmed, f"{tmp_dir}/reservation.ics")
        ics_text = ics_path.read_text(encoding="utf-8")
    assert "BEGIN:VEVENT" in ics_text, ics_text
    assert "SUMMARY:Trattoria Milano" in ics_text, ics_text
    assert "DTSTART:20260807T183000" in ics_text, ics_text
    assert "DTEND:20260807T193000" in ics_text, ics_text
    assert "LOCATION:near_office" in ics_text, ics_text
    print("PASS: booking pipeline (draft -> approve -> .ics) produced a correct reservation")


def main():
    try:
        asyncio.run(run())
    except AssertionError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
