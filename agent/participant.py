"""
Participant agent (PROTOCOL.md v3 section 1): one process per device.

Loads only its own fixture record, connects to the transport, and on each
proposed candidate replies with a vote. Never sends busy_blocks or its full
time_scores map -- only one decision + time_score per proposed candidate,
per round.

**v5:** every time-phase agree/disagree decision is now also independently
answered by the on-device model (agent/npu_reasoning.decide_vote),
reasoning over this device's own real calendar data. It's a verification
gate, not the decision-maker -- protocol.vote_for()'s deterministic
availability check remains authoritative on the wire; the model's answer
must match it or the mismatch is logged and the deterministic answer wins
regardless (see npu_reasoning.py's module docstring for why an
LLM-decides design was tried and rejected first). A missing/unavailable
model degrades to "unverified," never to blocking the negotiation.
"""

import argparse
import asyncio
import logging

import websockets

from agent import npu_reasoning, protocol

logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")


async def _decide_time_vote(log, me: dict, candidate: dict) -> dict:
    """Decide this device's agree/disagree vote for one proposed time slot.

    protocol.vote_for()'s deterministic availability check is authoritative
    -- it's what actually goes on the wire. The on-device model
    (npu_reasoning.decide_vote) independently reasons over this same
    device's real busy_blocks and must reach the same conclusion; a
    mismatch (or the model being unavailable/unparseable) is logged, but
    the deterministic answer is used either way, so a small model's
    arithmetic mistakes can't break consensus.
    """
    vote = protocol.vote_for(me, candidate)
    decision, explanation, backend, gen_s, n_tokens = await asyncio.to_thread(
        npu_reasoning.decide_vote, me, candidate
    )
    if decision is None:
        log.info("round: LLM verification unavailable for %s, using deterministic answer -> %s",
                  candidate["id"], vote["decision"])
        return vote

    if decision == vote["decision"]:
        log.info("[NPU verify] LLM independently confirmed %s -> %s", candidate["id"], decision)
    else:
        log.warning(
            "[NPU verify] LLM answered %s but the deterministic availability check says %s for %s "
            "-- using the deterministic answer",
            decision, vote["decision"], candidate["id"],
        )
    log.info("[NPU %s] %s", backend, explanation)
    tok_s = n_tokens / gen_s if gen_s else 0.0
    log.info("[NPU telemetry] backend=%s tokens=%s latency=%.2fs (%.1f tok/s)", backend, n_tokens, gen_s, tok_s)
    return vote


async def _narrate_venue_vote(log, with_npu_reasoning: bool, me: dict, venue: dict, vote: dict) -> None:
    """Fire the on-device NPU narration for a venue preference vote
    (telemetry only -- venue voting has no agree/disagree decision to make,
    see npu_reasoning.py's module docstring). Logs a dedicated
    [NPU telemetry] line with backend/timing so there's something concrete
    to point at on stage (DEMO.md's on-device-inference beat), since this
    doesn't currently reach the dashboard."""
    if not with_npu_reasoning:
        return
    explanation, backend, gen_s, n_tokens = await asyncio.to_thread(
        npu_reasoning.explain_venue_vote, me, venue, vote
    )
    if explanation:
        log.info("[NPU %s] %s", backend, explanation)
        tok_s = n_tokens / gen_s if gen_s else 0.0
        log.info("[NPU telemetry] backend=%s tokens=%s latency=%.2fs (%.1f tok/s)", backend, n_tokens, gen_s, tok_s)


async def run_participant(device_id: str, fixture_path: str, uri: str, with_npu_reasoning: bool = False) -> dict:
    log = logging.getLogger(device_id)
    fixture = protocol.load_fixture(fixture_path)
    me = protocol.own_participant(fixture, device_id)

    async with websockets.connect(uri) as ws:
        log.info("connected")
        session_id = None
        results = {}
        while len(results) < 2:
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
            phase = data.get("phase", "time")

            if msg_type == protocol.PLAN_REQUEST:
                log.info("plan_request (%s): %s", phase, data["request"])

            elif msg_type == protocol.PROPOSE:
                candidate_id = data["candidate_id"]
                round_no = data["round"]

                if phase == "venue":
                    venue = protocol.venue_by_id(fixture, candidate_id)
                    vote = protocol.vote_for_venue(me, venue)
                    log.info("venue round %s: propose %s -> preference_score=%s",
                             round_no, candidate_id, vote["preference_score"])
                    await _narrate_venue_vote(log, with_npu_reasoning, me, venue, vote)
                    reply_payload = {
                        "device_id": device_id,
                        "candidate_id": candidate_id,
                        "round": round_no,
                        "phase": "venue",
                        **vote,
                    }
                else:
                    candidate = protocol.candidate_by_id(fixture, candidate_id)
                    vote = await _decide_time_vote(log, me, candidate)
                    log.info("round %s: propose %s -> %s", round_no, candidate_id, vote["decision"])
                    reply_payload = {
                        "device_id": device_id,
                        "candidate_id": candidate_id,
                        "round": round_no,
                        **vote,
                    }

                reply = protocol.make_envelope(protocol.VOTE, device_id, session_id, reply_payload)
                await ws.send(protocol.encode(reply))

            elif msg_type == protocol.CONSENSUS:
                log.info("consensus (%s): %s (%s)", phase, data["winner"], data["consensus_type"])
                results[phase] = data

        return results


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
    parser.add_argument(
        "--with-npu-reasoning",
        action="store_true",
        help="Narrate each venue preference vote with a one-sentence on-device NPU "
             "explanation (telemetry only -- venue voting has no decision to influence; "
             "degrades silently if the model isn't available). Time-phase votes always "
             "attempt an on-device LLM decision regardless of this flag -- see "
             "agent/npu_reasoning.decide_vote.",
    )
    args = parser.parse_args()

    uri = f"ws://{args.host}:{args.port}/ws/{args.room_id}/{args.device_id}"
    asyncio.run(run_participant(args.device_id, args.fixture, uri, args.with_npu_reasoning))


if __name__ == "__main__":
    main()
