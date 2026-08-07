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

from agent import booking, protocol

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


async def _run_time_phase(ws, device_id: str, session_id: str, fixture: dict, expected_devices: list,
                           wire_expected: list, self_participant: dict, also_participant: str) -> dict:
    """PROTOCOL.md section 2 time negotiation, unchanged from Phase 1: propose
    each candidate slot in order until a round is unanimous, else compromise.
    Messages carry no "phase" key -- this is the original wire shape,
    kept byte-for-byte so existing peers/tests never see a difference."""
    weights = fixture["scoring_weights"]
    candidates = fixture["candidates"]
    total_devices = len(expected_devices)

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
                "end_time": candidate["end_time"],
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


async def _run_venue_phase(ws, device_id: str, session_id: str, fixture: dict, expected_devices: list,
                            wire_expected: list, self_participant: dict, also_participant: str) -> dict:
    """PROTOCOL.md v4 section 9: venue negotiation. Unlike the time phase,
    a venue has no hard availability cutoff -- it's pure preference -- so
    every venue is proposed and scored (no early stop on unanimity), then
    the coordinator picks the highest average preference_score, tie-broken
    by original venue_candidates order (same rule as the time phase's
    compromise tie-break, section 8.4)."""
    venues = fixture["venue_candidates"]

    await ws.send(
        protocol.encode(
            protocol.make_envelope(
                protocol.PLAN_REQUEST,
                device_id,
                session_id,
                {
                    "phase": "venue",
                    "event_type": "dinner_venue",
                    "request": "Pick a venue for the group dinner.",
                    "candidates": [v["id"] for v in venues],
                },
            )
        )
    )

    venue_scores = {}
    for round_no, venue in enumerate(venues, start=1):
        await ws.send(
            protocol.encode(
                protocol.make_envelope(
                    protocol.PROPOSE,
                    device_id,
                    session_id,
                    {"phase": "venue", "candidate_id": venue["id"], "round": round_no},
                )
            )
        )

        votes = await _collect_round_votes(ws, round_no, set(wire_expected))
        if self_participant is not None:
            votes.append({"device_id": also_participant, **protocol.vote_for_venue(self_participant, venue)})

        score = protocol.score_venue_round(votes)
        log.info("venue round %s (%s): preference_score=%s", round_no, venue["id"], score["preference_score"])
        venue_scores[venue["id"]] = score["preference_score"]

    winner = max(venues, key=lambda v: venue_scores[v["id"]])
    consensus_payload = {
        "phase": "venue",
        "winner": winner["id"],
        "label": winner["label"],
        "cuisine": winner["cuisine"],
        "location": winner["location"],
        "budget_tier": winner["budget_tier"],
        "consensus_type": "highest_preference",
        "preference_score": venue_scores[winner["id"]],
        "agreed_by": list(expected_devices),
    }
    await ws.send(protocol.encode(protocol.make_envelope(protocol.CONSENSUS, device_id, session_id, consensus_payload)))
    log.info("venue consensus: %s (preference_score=%s)", winner["id"], venue_scores[winner["id"]])
    return consensus_payload


async def run_coordinator(
    device_id: str,
    fixture_path: str,
    uri: str,
    expected_devices: list,
    also_participant: str = None,
) -> dict:
    fixture = protocol.load_fixture(fixture_path)
    session_id = uuid.uuid4().hex

    self_participant = protocol.own_participant(fixture, also_participant) if also_participant else None
    wire_expected = [d for d in expected_devices if d != also_participant]

    async with websockets.connect(uri) as ws:
        log.info("connected as %s, session %s", device_id, session_id)

        log.info("waiting for host's start_negotiation signal...")
        await _wait_for_start_signal(ws)
        log.info("received start_negotiation -- beginning plan_request")

        time_consensus = await _run_time_phase(
            ws, device_id, session_id, fixture, expected_devices, wire_expected, self_participant, also_participant,
        )
        venue_consensus = await _run_venue_phase(
            ws, device_id, session_id, fixture, expected_devices, wire_expected, self_participant, also_participant,
        )

        return {"time": time_consensus, "venue": venue_consensus, "session_id": session_id}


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
    parser.add_argument(
        "--auto-approve",
        action="store_true",
        help="Once time+venue consensus is reached, build a reservation draft, approve it "
             "(agent/booking.py -- stands in for the UI approval step, since the dashboard "
             "isn't wired to this protocol yet), and write a real .ics file to data/output/.",
    )
    args = parser.parse_args()

    fixture = protocol.load_fixture(args.fixture)
    expected_devices = (
        args.expected_devices.split(",")
        if args.expected_devices
        else [p["device_id"] for p in fixture["participants"]]
    )

    uri = f"ws://{args.host}:{args.port}/ws/{args.room_id}/{args.device_id}"
    result = asyncio.run(
        run_coordinator(args.device_id, args.fixture, uri, expected_devices, args.also_participant)
    )

    if args.auto_approve:
        draft = booking.build_reservation_draft(result["time"], result["venue"], expected_devices)
        confirmed = booking.approve_reservation(draft)
        ics_path = booking.write_ics_file(confirmed, booking.default_ics_path(result["session_id"]))
        log.info("reservation confirmed, wrote %s", ics_path)


if __name__ == "__main__":
    main()
