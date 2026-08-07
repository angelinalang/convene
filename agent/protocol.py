"""
Shared envelope, availability, and scoring logic for the negotiation agent.

Implements docs/PROTOCOL.md v3 sections 3-5: the wire envelope shape, the
per-round local availability check (the "acceptability matrix", section 4),
and the round scoring formula (section 5). Field names and math match
docs/CONTRACTS.md and evals/run_scenario.py exactly so the live agent
reproduces the fixture's expected_scores.
"""

import json
from datetime import datetime
from statistics import mean

PLAN_REQUEST = "plan_request"
PROPOSE = "propose"
VOTE = "vote"
CONSENSUS = "consensus"

# v5: broadcast alongside a time-phase vote (and optionally a venue
# preference vote), carrying the on-device LLM's own answer for that one
# candidate -- never influences the vote itself (see agent/npu_reasoning.py
# and agent/participant.py's module docstrings), it's purely so the
# dashboard has something real to render instead of this only ever
# reaching a console log. Same privacy boundary as VOTE: one device's own
# answer for one candidate, never another device's data.
NPU_NARRATION = "npu_narration"

AGREE = "agree"
DISAGREE = "disagree"


def make_envelope(type_: str, from_: str, session_id: str, payload: dict) -> dict:
    """Build one negotiation-protocol message, wire-shaped to conform to
    server.py's transport contract: every envelope on the bus is strictly
    `{from, to, payload}`, and `payload` is opaque to the server (never
    inspected or mutated). The negotiation protocol's own fields --
    `type`, `session_id`, and the message body -- live *inside* `payload`,
    not at the envelope's top level, so a negotiation message is
    indistinguishable, transport-wise, from any other traffic on the bus.

    `to` is left `None` (server.py's broadcast sentinel meaning) since
    every negotiation message so far -- plan_request, propose, vote,
    consensus -- is meant for every other participant in the room, not
    one specific recipient.
    """
    return {
        "from": from_,
        "to": None,
        "payload": {"type": type_, "session_id": session_id, "data": payload},
    }


def encode(envelope: dict) -> str:
    return json.dumps(envelope)


def decode(raw: str) -> dict:
    return json.loads(raw)


def load_fixture(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def own_participant(fixture: dict, device_id: str) -> dict:
    """Return only the one participant block for device_id.

    A participant process must never hold another device's calendar or
    preferences in memory -- this is the privacy boundary from
    CONTRACTS.md/PROTOCOL.md section 6, enforced here rather than left to
    convention.
    """
    for p in fixture["participants"]:
        if p["device_id"] == device_id:
            return p
    raise KeyError(f"no participant with device_id={device_id!r} in fixture")


def candidate_by_id(fixture: dict, candidate_id: str) -> dict:
    for c in fixture["candidates"]:
        if c["id"] == candidate_id:
            return c
    raise KeyError(f"no candidate with id={candidate_id!r} in fixture")


def venue_by_id(fixture: dict, venue_id: str) -> dict:
    for v in fixture["venue_candidates"]:
        if v["id"] == venue_id:
            return v
    raise KeyError(f"no venue with id={venue_id!r} in fixture")


def _time_to_minutes(t: str) -> int:
    h, m = map(int, t.split(":"))
    return h * 60 + m


def is_available(participant: dict, candidate: dict) -> bool:
    """PROTOCOL.md section 4 acceptability matrix.

    conflict <=> block_day == slot_day AND busy_start < slot_end AND
    busy_end > slot_start. Boundary touches are not conflicts. Mirrors
    evals/run_scenario.py's is_available so the live agent and the offline
    scorer agree.
    """
    candidate_day = datetime.strptime(candidate["date"], "%Y-%m-%d").strftime("%A").lower()
    cand_start = _time_to_minutes(candidate["start_time"])
    cand_end = _time_to_minutes(candidate["end_time"])

    for block in participant["calendar"]["busy_blocks"]:
        if block["day"].lower() != candidate_day:
            continue
        if _time_to_minutes(block["start"]) < cand_end and _time_to_minutes(block["end"]) > cand_start:
            return False

    return True


def vote_for(participant: dict, candidate: dict) -> dict:
    """Derive one device's vote for one candidate, locally.

    time_score rides along per PROTOCOL.md section 8.9 -- it is reported for
    scoring/telemetry but is not itself the agree/disagree cutoff.
    """
    decision = AGREE if is_available(participant, candidate) else DISAGREE
    time_score = participant["preferences"]["time_scores"][candidate["id"]]
    return {"decision": decision, "time_score": time_score}


def vote_for_venue(participant: dict, venue: dict) -> dict:
    """Derive one device's preference vote for one venue, locally.

    Unlike vote_for() (time phase), venue selection has no hard
    availability cutoff -- a restaurant doesn't conflict with a calendar --
    so this is pure preference, no decision field. Only that one venue's
    score is revealed, same one-at-a-time discipline as the time phase's
    privacy boundary (never the participant's whole venue_scores map).
    """
    return {"preference_score": participant["preferences"]["venue_scores"][venue["id"]]}


def score_venue_round(votes: list) -> dict:
    """Mean preference_score across all devices' votes for one venue."""
    return {"preference_score": round(mean(v["preference_score"] for v in votes), 2)}


def score_round(votes: list, total_devices: int, weights: dict) -> dict:
    """PROTOCOL.md section 5 scoring, applied to one round's votes.

    Works for both the unanimous path (availability_score comes out to 10.0
    by construction when every vote agrees) and the compromise fallback
    (partial agreement).
    """
    agree_votes = [v for v in votes if v["decision"] == AGREE]
    availability_count = len(agree_votes)
    availability_score = round((availability_count / total_devices) * 10.0, 2)
    preference_score = round(mean(v["time_score"] for v in agree_votes), 2) if agree_votes else 0.0
    final_score = round(
        weights["availability"] * availability_score + weights["time_preference"] * preference_score,
        2,
    )
    return {
        "availability_count": availability_count,
        "availability_score": availability_score,
        "preference_score": preference_score,
        "final_score": final_score,
    }
