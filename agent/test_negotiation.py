"""
Integration test: runs the coordinator + all 3 fixture participants against
the real server.py WebSocket transport (not the offline scorer) and asserts
the live negotiation reproduces the fixture's expected_winner.

Usage (from repo root, with the venv active):
    python -m agent.test_negotiation
"""

import asyncio
import json
import sys

import uvicorn
import websockets

from agent import coordinator, participant, protocol

HOST = "127.0.0.1"
PORT = 8123
FIXTURE = "data/fixtures/scenario_team_dinner.json"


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

    base_uri = f"ws://{HOST}:{PORT}/ws/negotiation"
    await _wait_for_server(f"{base_uri}/_healthcheck")

    fixture = protocol.load_fixture(FIXTURE)
    device_ids = [p["device_id"] for p in fixture["participants"]]

    # Patch websockets.WebSocketClientProtocol.send is overkill; instead spy
    # by wrapping protocol.encode so we can inspect every envelope a
    # participant actually puts on the wire.
    seen_votes = []
    orig_encode = protocol.encode

    def spying_encode(envelope):
        if envelope["type"] == protocol.VOTE:
            seen_votes.append(envelope["payload"])
        return orig_encode(envelope)

    protocol.encode = spying_encode
    try:
        participant_tasks = [
            asyncio.create_task(participant.run_participant(d, FIXTURE, f"{base_uri}/{d}"))
            for d in device_ids
        ]
        await asyncio.sleep(0.3)  # let participants connect before plan_request goes out

        consensus = await coordinator.run_coordinator(
            "coordinator", FIXTURE, f"{base_uri}/coordinator", device_ids
        )
        await asyncio.gather(*participant_tasks)
    finally:
        protocol.encode = orig_encode
        server.should_exit = True
        await server_task

    expected = fixture["expected_winner"]
    assert consensus["winner"] == expected["candidate_id"], consensus
    assert consensus["consensus_type"] == "unanimous", consensus
    assert consensus["final_score"] == expected["final_score"], consensus
    print(f"PASS: live negotiation converged on {consensus['winner']} "
          f"(final_score={consensus['final_score']}, consensus_type={consensus['consensus_type']})")

    for vote in seen_votes:
        assert "busy_blocks" not in vote, f"privacy boundary violated: {vote}"
        assert "time_scores" not in vote, f"privacy boundary violated (full map leaked): {vote}"
        assert set(vote.keys()) == {"device_id", "candidate_id", "round", "decision", "time_score"}, vote
    print(f"PASS: privacy boundary held across {len(seen_votes)} votes on the wire "
          f"(no busy_blocks / full time_scores map ever sent)")


def main():
    try:
        asyncio.run(run())
    except AssertionError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
