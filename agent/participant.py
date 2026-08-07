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


async def _send_npu_narration(
    ws, device_id: str, session_id: str, candidate_id: str, round_no: int, phase: str,
    llm_decision, matched, explanation, backend, gen_s, n_tokens,
) -> None:
    """Broadcast the on-device model's own answer for one candidate onto the
    wire (protocol.NPU_NARRATION), so the dashboard has real data to render
    instead of this only ever reaching a console log. Never sent if the
    model produced nothing at all (unavailable and unparseable both) --
    still worth sending on a parse failure, since "the model answered but
    we couldn't use it" is itself real information for the dashboard.
    """
    payload = {
        "device_id": device_id,
        "candidate_id": candidate_id,
        "round": round_no,
        "phase": phase,
        "llm_decision": llm_decision,
        "matched_deterministic": matched,
        "explanation": explanation,
        "backend": backend,
        "tokens": n_tokens,
        "latency_s": round(gen_s, 3) if gen_s is not None else None,
    }
    envelope = protocol.make_envelope(protocol.NPU_NARRATION, device_id, session_id, payload)
    await ws.send(protocol.encode(envelope))


async def _decide_time_vote(ws, log, device_id: str, session_id: str, me: dict, candidate: dict, round_no: int) -> dict:
    """Decide this device's agree/disagree vote for one proposed time slot.

    protocol.vote_for()'s deterministic availability check is authoritative
    -- it's what actually goes on the wire. The on-device model
    (npu_reasoning.decide_vote) independently reasons over this same
    device's real busy_blocks and must reach the same conclusion; a
    mismatch (or the model being unavailable/unparseable) is logged, but
    the deterministic answer is used either way, so a small model's
    arithmetic mistakes can't break consensus. Either way, broadcasts what
    happened as a separate NPU_NARRATION message (see _send_npu_narration)
    so the dashboard can show it.
    """
    vote = protocol.vote_for(me, candidate)
    decision, explanation, backend, gen_s, n_tokens = await asyncio.to_thread(
        npu_reasoning.decide_vote, me, candidate
    )
    if decision is None:
        log.info("round: LLM verification unavailable for %s, using deterministic answer -> %s",
                  candidate["id"], vote["decision"])
        await _send_npu_narration(
            ws, device_id, session_id, candidate["id"], round_no, "time",
            None, None, None, None, None, None,
        )
        return vote

    matched = decision == vote["decision"]
    if matched:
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
    await _send_npu_narration(
        ws, device_id, session_id, candidate["id"], round_no, "time",
        decision, matched, explanation, backend, gen_s, n_tokens,
    )
    return vote


async def _narrate_venue_vote(
    ws, log, with_npu_reasoning: bool, device_id: str, session_id: str, me: dict, venue: dict, vote: dict, round_no: int,
) -> None:
    """Fire the on-device NPU narration for a venue preference vote (venue
    voting has no agree/disagree decision to make, see npu_reasoning.py's
    module docstring, so there's no llm_decision/matched here -- just the
    explanation). Broadcasts an NPU_NARRATION message so the dashboard can
    show it, same as the time-phase path."""
    if not with_npu_reasoning:
        return
    explanation, backend, gen_s, n_tokens = await asyncio.to_thread(
        npu_reasoning.explain_venue_vote, me, venue, vote
    )
    if explanation:
        log.info("[NPU %s] %s", backend, explanation)
        tok_s = n_tokens / gen_s if gen_s else 0.0
        log.info("[NPU telemetry] backend=%s tokens=%s latency=%.2fs (%.1f tok/s)", backend, n_tokens, gen_s, tok_s)
        await _send_npu_narration(
            ws, device_id, session_id, venue["id"], round_no, "venue",
            None, None, explanation, backend, gen_s, n_tokens,
        )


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
                    await _narrate_venue_vote(
                        ws, log, with_npu_reasoning, device_id, session_id, me, venue, vote, round_no,
                    )
                    reply_payload = {
                        "device_id": device_id,
                        "candidate_id": candidate_id,
                        "round": round_no,
                        "phase": "venue",
                        **vote,
                    }
                else:
                    candidate = protocol.candidate_by_id(fixture, candidate_id)
                    vote = await _decide_time_vote(ws, log, device_id, session_id, me, candidate, round_no)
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
