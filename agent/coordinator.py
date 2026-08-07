"""
Coordinator agent (PROTOCOL.md v3 section 1): a fixed/simulated agent that
announces the shared candidate slots, proposes them one at a time, tallies
each round's votes, and declares the result. Never sees a raw calendar and
cannot override a vote -- it routes and tallies, it does not decide.
"""

import argparse
import asyncio
import logging
import uuid

import websockets

from agent import protocol

logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")
log = logging.getLogger("coordinator")


async def _collect_round_votes(ws, round_no: int, expected_from_wire: set) -> list:
    """wait_all quorum policy (PROTOCOL.md section 7 default): block until
    every expected device's vote for this round has arrived."""
    remaining = set(expected_from_wire)
    votes = []
    while remaining:
        raw = await ws.recv()
        envelope = protocol.decode(raw)

        # Same reasoning as participant.py: server.py's own presence/error
        # frames ride the same bus and have no `type` inside `payload` --
        # skip anything that isn't a negotiation-protocol message.
        msg = envelope.get("payload") or {}
        if msg.get("type") != protocol.VOTE:
            continue
        payload = msg["data"]
        if payload["round"] != round_no or payload["device_id"] not in remaining:
            continue
        remaining.discard(payload["device_id"])
        votes.append(payload)
    return votes


async def _wait_for_start_signal(ws) -> None:
    """Block until the room's host sends
    `{"control": {"action": "start_negotiation"}}` (see server.py and
    ROOM-ADMISSION-PLAN.md section 4.3). This is the human "green light"
    -- the coordinator otherwise used to fire `plan_request` the instant
    it connected. `control` is a transport-level sibling of `payload`,
    not a negotiation message, so it's read directly off the decoded
    envelope rather than through the payload/type path `_collect_round_votes`
    uses. Any other traffic seen while waiting (presence events, other
    control actions like `connected`/`pending_joined` meant for the host,
    etc.) is simply skipped -- the coordinator has nothing to do with it
    either way.
    """
    while True:
        raw = await ws.recv()
        envelope = protocol.decode(raw)
        control = envelope.get("control")
        if control and control.get("action") == "start_negotiation":
            return


def _resolve_compromise(round_history: list) -> dict:
    """PROTOCOL.md section 8.4 tie-break: highest availability_count, then
    highest final_score, then original candidate order (stable sort)."""
    ranked = sorted(round_history, key=lambda r: (-r["score"]["availability_count"], -r["score"]["final_score"]))
    return ranked[0]


async def run_coordinator(
    device_id: str,
    fixture_path: str,
    uri: str,
    expected_devices: list,
    also_participant: str = None,
) -> dict:
    fixture = protocol.load_fixture(fixture_path)
    weights = fixture["scoring_weights"]
    candidates = fixture["candidates"]
    session_id = uuid.uuid4().hex
    total_devices = len(expected_devices)

    self_participant = protocol.own_participant(fixture, also_participant) if also_participant else None
    wire_expected = [d for d in expected_devices if d != also_participant]

    async with websockets.connect(uri) as ws:
        log.info("connected as %s, session %s", device_id, session_id)

        log.info("waiting for host's start_negotiation signal...")
        await _wait_for_start_signal(ws)
        log.info("received start_negotiation -- beginning plan_request")

        await ws.send(
            protocol.encode(
                protocol.make_envelope(
                    protocol.PLAN_REQUEST,
                    device_id,
                    session_id,
                    {
                        "event_type": fixture["scenario"]["event_type"],
                        "request": fixture["scenario"]["request"],
                        "candidates": [c["id"] for c in candidates],
                    },
                )
            )
        )

        round_history = []
        for round_no, candidate in enumerate(candidates, start=1):
            await ws.send(
                protocol.encode(
                    protocol.make_envelope(
                        protocol.PROPOSE,
                        device_id,
                        session_id,
                        {"candidate_id": candidate["id"], "round": round_no},
                    )
                )
            )

            votes = await _collect_round_votes(ws, round_no, set(wire_expected))
            if self_participant is not None:
                votes.append({"device_id": also_participant, **protocol.vote_for(self_participant, candidate)})

            score = protocol.score_round(votes, total_devices, weights)
            log.info(
                "round %s (%s): %s/%s agree, final_score=%s",
                round_no, candidate["id"], score["availability_count"], total_devices, score["final_score"],
            )
            round_history.append({"candidate": candidate, "votes": votes, "score": score})

            if score["availability_count"] == total_devices:
                consensus_payload = {
                    "winner": candidate["id"],
                    "label": candidate["label"],
                    "date": candidate["date"],
                    "start_time": candidate["start_time"],
                    "consensus_type": "unanimous",
                    "final_score": score["final_score"],
                    "availability_count": score["availability_count"],
                    "agreed_by": list(expected_devices),
                }
                await ws.send(protocol.encode(protocol.make_envelope(protocol.CONSENSUS, device_id, session_id, consensus_payload)))
                log.info("unanimous consensus: %s (final_score=%s)", candidate["id"], score["final_score"])
                return consensus_payload

        winning_round = _resolve_compromise(round_history)
        candidate = winning_round["candidate"]
        agreed_by = [v["device_id"] for v in winning_round["votes"] if v["decision"] == protocol.AGREE]
        consensus_payload = {
            "winner": candidate["id"],
            "label": candidate["label"],
            "date": candidate["date"],
            "start_time": candidate["start_time"],
            "consensus_type": "compromise",
            "final_score": winning_round["score"]["final_score"],
            "availability_count": winning_round["score"]["availability_count"],
            "agreed_by": agreed_by,
        }
        await ws.send(protocol.encode(protocol.make_envelope(protocol.CONSENSUS, device_id, session_id, consensus_payload)))
        log.info("compromise consensus: %s (final_score=%s)", candidate["id"], winning_round["score"]["final_score"])
        return consensus_payload


def main():
    parser = argparse.ArgumentParser(description="Convene negotiation coordinator agent.")
    parser.add_argument("--device-id", default="coordinator")
    parser.add_argument("--fixture", default="data/fixtures/scenario_team_dinner.json")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--room-id",
        default="demo-room",
        help="server.py room_id to connect into (server.py routes per-room; the wire protocol itself has no concept of rooms).",
    )
    parser.add_argument(
        "--expected-devices",
        default=None,
        help="Comma-separated device_ids to wait on (default: every participant in the fixture).",
    )
    parser.add_argument(
        "--also-participant",
        default=None,
        help="device_id from the fixture this same process should also vote as (PROTOCOL.md section 1: one device may play both roles).",
    )
    args = parser.parse_args()

    fixture = protocol.load_fixture(args.fixture)
    expected_devices = (
        args.expected_devices.split(",")
        if args.expected_devices
        else [p["device_id"] for p in fixture["participants"]]
    )

    uri = f"ws://{args.host}:{args.port}/ws/{args.room_id}/{args.device_id}"
    asyncio.run(run_coordinator(args.device_id, args.fixture, uri, expected_devices, args.also_participant))


if __name__ == "__main__":
    main()
