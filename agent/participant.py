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

from agent import npu_reasoning, protocol

logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")


async def run_participant(device_id: str, fixture_path: str, uri: str, with_npu_reasoning: bool = False) -> dict:
    log = logging.getLogger(device_id)
    fixture = protocol.load_fixture(fixture_path)
    me = protocol.own_participant(fixture, device_id)

    async with websockets.connect(uri) as ws:
        log.info("connected")
        session_id = None
        while True:
            raw = await ws.recv()
            envelope = protocol.decode(raw)
            msg_type = envelope.get("type")
            if msg_type is None:
                # server.py transport control frame (presence join/leave,
                # error) -- not a PROTOCOL.md envelope, no "type"/"session_id".
                continue
            session_id = envelope.get("session_id") or session_id

            if msg_type == protocol.PLAN_REQUEST:
                log.info("plan_request: %s", envelope["payload"]["request"])

            elif msg_type == protocol.PROPOSE:
                candidate_id = envelope["payload"]["candidate_id"]
                round_no = envelope["payload"]["round"]
                candidate = protocol.candidate_by_id(fixture, candidate_id)
                vote = protocol.vote_for(me, candidate)
                log.info("round %s: propose %s -> %s", round_no, candidate_id, vote["decision"])

                if with_npu_reasoning:
                    explanation, backend = await asyncio.to_thread(
                        npu_reasoning.explain_vote, me, candidate, vote
                    )
                    if explanation:
                        log.info("[NPU %s] %s", backend, explanation)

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
                log.info("consensus: %s (%s)", envelope["payload"]["winner"], envelope["payload"]["consensus_type"])
                return envelope["payload"]


def main():
    parser = argparse.ArgumentParser(description="Convene negotiation participant agent.")
    parser.add_argument("--device-id", required=True)
    parser.add_argument("--fixture", default="data/fixtures/scenario_team_dinner.json")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--room",
        default="negotiation",
        help="server.py room id (transport-level; must match the coordinator's --room).",
    )
    parser.add_argument(
        "--with-npu-reasoning",
        action="store_true",
        help="Narrate each vote with a one-sentence on-device NPU explanation (telemetry "
             "only -- never influences decision/time_score; degrades silently if the NPU "
             "venv/model isn't available).",
    )
    args = parser.parse_args()

    uri = f"ws://{args.host}:{args.port}/ws/{args.room}/{args.device_id}"
    asyncio.run(run_participant(args.device_id, args.fixture, uri, args.with_npu_reasoning))


if __name__ == "__main__":
    main()
