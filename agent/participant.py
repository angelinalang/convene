"""
Participant agent (PROTOCOL.md v3 section 1): one process per device.

Loads only its own fixture record, connects to the transport, and on each
proposed candidate checks local availability and replies with a vote. Never
sends busy_blocks or its full time_scores map -- only one decision +
time_score per proposed candidate, per round.
"""

import argparse
import asyncio
import logging

import websockets

from agent import protocol

logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")


async def run_participant(device_id: str, fixture_path: str, uri: str) -> dict:
    log = logging.getLogger(device_id)
    fixture = protocol.load_fixture(fixture_path)
    me = protocol.own_participant(fixture, device_id)

    async with websockets.connect(uri) as ws:
        log.info("connected")
        session_id = None
        while True:
            raw = await ws.recv()
            envelope = protocol.decode(raw)

            # server.py's own traffic -- presence announcements, error
            # frames -- rides the same bus and has no `type` inside
            # `payload` (it's not a negotiation-protocol message at all).
            # Skip anything that isn't ours rather than assuming every
            # envelope on the wire is a negotiation message.
            msg = envelope.get("payload") or {}
            msg_type = msg.get("type")
            if msg_type is None:
                continue

            session_id = msg.get("session_id") or session_id
            data = msg.get("data", {})

            if msg_type == protocol.PLAN_REQUEST:
                log.info("plan_request: %s", data["request"])

            elif msg_type == protocol.PROPOSE:
                candidate_id = data["candidate_id"]
                round_no = data["round"]
                candidate = protocol.candidate_by_id(fixture, candidate_id)
                vote = protocol.vote_for(me, candidate)
                log.info("round %s: propose %s -> %s", round_no, candidate_id, vote["decision"])
                reply = protocol.make_envelope(
                    protocol.VOTE,
                    device_id,
                    session_id,
                    {
                        "device_id": device_id,
                        "candidate_id": candidate_id,
                        "round": round_no,
                        **vote,
                    },
                )
                await ws.send(protocol.encode(reply))

            elif msg_type == protocol.CONSENSUS:
                log.info("consensus: %s (%s)", data["winner"], data["consensus_type"])
                return data


def main():
    parser = argparse.ArgumentParser(description="Convene negotiation participant agent.")
    parser.add_argument("--device-id", required=True)
    parser.add_argument("--fixture", default="data/fixtures/scenario_team_dinner.json")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--room-id",
        default="demo-room",
        help="server.py room_id to connect into (server.py routes per-room; the wire protocol itself has no concept of rooms).",
    )
    args = parser.parse_args()

    uri = f"ws://{args.host}:{args.port}/ws/{args.room_id}/{args.device_id}"
    asyncio.run(run_participant(args.device_id, args.fixture, uri))


if __name__ == "__main__":
    main()
