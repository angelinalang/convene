#!/usr/bin/env python3
"""
Mock natural-language negotiation, using Nishi's fixture characters
(Alex/device_001, Jordan/device_002, Sam/device_003) and their real
constraints (calendar conflicts, dietary needs, budget, timing), but with
NO fixed message schema -- just free-form chat, the way an LLM-driven
agent would actually talk.

This deliberately does NOT use CONTRACTS.md's `type: plan_request |
availability | consensus` envelope. That fixed-type design assumes you can
enumerate the message space in advance, which fights against how an
LLM-based agent actually communicates. Instead, `payload` here is just
`{"message": "<free text>"}` (+ a display `name`) -- the broadest possible
shape. The transport doesn't care either way; it never inspects payload.

IMPORTANT: each connection here is an AGENT representing its human, not a
simulation of the human itself. Agents speak in third person about their
person's constraints ("Alex has a client call...") rather than
impersonating them in first person ("I've got a client call..."). The
`name` field in each payload is the agent's own identity (e.g. "Alex's
agent"), not the human's name -- the dashboard should be able to tell at
a glance it's watching agents negotiate on behalf of people, not the
people themselves.

This is TEMPORARY scaffolding for demoing the dashboard as a live
chatroom, scoreboard, and consensus banner. Once Sanket's real
agent/protocol exists, this script (and the dashboard's matching
"temporary parsing") gets reworked to match whatever shape his agents
actually produce.

The scripted dialogue is hand-written, but every constraint AND every
score referenced in it is real, straight out of
data/fixtures/scenario_team_dinner.json:
  - Alex: client call at 7:30 PM Friday -> must wrap by then.
  - Jordan: gym Friday until 6:30 PM sharp, vegetarian.
  - Sam: family call at 7:30 PM Friday, budget-conscious.
  - Each agent's `proposal` scores are pulled directly from that
    participant's `preferences.time_scores` in the fixture. The
    dashboard's sidebar averages these live as they arrive; the
    resulting averages for friday_1800/1830/1900 land on exactly the
    fixture's own `expected_scores[...].preference_score` values, since
    that's the same arithmetic (mean of available participants' scores).
It converges on the fixture's deterministic answer: Friday 6:30 PM
(candidate id `friday_1830`, the only slot with 3/3 availability).

Usage (from repo root, with server.py already running separately):

    .venv/bin/python tools/fixture_conversation.py
    .venv/bin/python tools/fixture_conversation.py --room demo-room

Requires: websockets (already in .venv)
"""

import argparse
import asyncio
import json
import sys

import websockets

HOST = "localhost:8000"
DEFAULT_ROOM = "demo-room"

ALEX = "device_001"
JORDAN = "device_002"
SAM = "device_003"

NAMES = {
    ALEX: "Alex's agent",
    JORDAN: "Jordan's agent",
    SAM: "Sam's agent",
}

BROADCAST = None

# Candidate slot details, straight from data/fixtures/scenario_team_dinner.json
# `candidates` (id/date/start_time/end_time/label unchanged).
CANDIDATES = {
    "friday_1800": {"id": "friday_1800", "label": "Friday 6:00 PM", "date": "2026-08-07", "start_time": "18:00", "end_time": "19:00"},
    "friday_1830": {"id": "friday_1830", "label": "Friday 6:30 PM", "date": "2026-08-07", "start_time": "18:30", "end_time": "19:30"},
    "friday_1900": {"id": "friday_1900", "label": "Friday 7:00 PM", "date": "2026-08-07", "start_time": "19:00", "end_time": "20:00"},
}

# Each agent's own `preferences.time_scores` from the fixture -- unchanged,
# not invented for this script.
TIME_SCORES = {
    ALEX: {"friday_1800": 9, "friday_1830": 10, "friday_1900": 8},
    JORDAN: {"friday_1830": 10, "friday_1900": 9},
    SAM: {"friday_1800": 10, "friday_1830": 9},
}

# Details added for the demo on top of the fixture's time-only scenario
# (see docs/STATUS.md's note on the DEMO.md vs fixture mismatch) --
# grounded in each participant's existing preference fields (Jordan's
# dietary, the group's budget/location talk), not invented from nothing.
CONSENSUS_DETAILS = {
    "cuisine": "Italian",
    "location": "near office",
    "budget": "mid-range",
    "dietary": "vegetarian-friendly",
}

# Each script entry is a dict:
#   delay: seconds to wait after the previous entry before sending
#   from / to: sender / recipient client_id (to=None means broadcast)
#   kind: "chat" | "proposal" | "consensus"
#   kind == "chat":       message: str
#   kind == "proposal":   candidate: one of CANDIDATES' keys
#   kind == "consensus":  candidate: one of CANDIDATES' keys
#
# These are AGENTS talking about their humans, in third person -- not the
# humans themselves. An agent reports its person's constraints and
# preferences and negotiates on their behalf; it never speaks as "I" for
# the human it represents.
SCRIPT: list[dict] = [
    {"delay": 1.0, "from": ALEX, "to": BROADCAST, "kind": "chat", "message":
        "Trying to lock down dinner this Friday on Alex's behalf. Alex has a "
        "client call at 7:30, so needs to be sitting down and mostly done by "
        "then. Proposing early-ish, 6:30 or 7?"},

    {"delay": 1.0, "from": ALEX, "to": BROADCAST, "kind": "proposal", "candidate": "friday_1800"},

    {"delay": 0.5, "from": ALEX, "to": BROADCAST, "kind": "proposal", "candidate": "friday_1830"},

    {"delay": 2.5, "from": JORDAN, "to": BROADCAST, "kind": "chat", "message":
        "6:30 is tight for Jordan -- gym runs Friday evenings and wraps right "
        "at 6:30. 7 or later works better on Jordan's end."},

    {"delay": 1.0, "from": JORDAN, "to": BROADCAST, "kind": "proposal", "candidate": "friday_1900"},

    {"delay": 2.5, "from": SAM, "to": BROADCAST, "kind": "chat", "message":
        "Sam's actually free earlier. 6 works great, and Sam's got a family "
        "call at 7:30 too, so also can't go too late."},

    {"delay": 1.0, "from": SAM, "to": BROADCAST, "kind": "proposal", "candidate": "friday_1800"},

    {"delay": 3.0, "from": ALEX, "to": JORDAN, "kind": "chat", "message":
        "If Jordan's gym ends right at 6:30, could 6:30 on the dot still "
        "work? Checking directly since it's close."},

    {"delay": 2.5, "from": JORDAN, "to": ALEX, "kind": "chat", "message":
        "Checked with Jordan -- that should be fine. Gym ends exactly at "
        "6:30, not after, so as long as no one's walking in the door at "
        "6:30:00 sharp, Jordan's good."},

    {"delay": 1.0, "from": JORDAN, "to": BROADCAST, "kind": "proposal", "candidate": "friday_1830"},

    {"delay": 2.5, "from": SAM, "to": BROADCAST, "kind": "chat", "message":
        "6:30 works for Sam too then. Should we lock in Friday, 6:30 PM?"},

    {"delay": 1.0, "from": SAM, "to": BROADCAST, "kind": "proposal", "candidate": "friday_1830"},

    {"delay": 2.0, "from": ALEX, "to": BROADCAST, "kind": "chat", "message":
        "Works for Alex. Locking in Friday 6:30 PM. One more thing, Jordan's "
        "vegetarian, so flagging that we need solid veggie options."},

    {"delay": 2.5, "from": JORDAN, "to": BROADCAST, "kind": "chat", "message":
        "Appreciate that. Jordan'd also like something mid-range and not too "
        "far from the office."},

    {"delay": 2.5, "from": SAM, "to": BROADCAST, "kind": "chat", "message":
        "Sam would lean budget-friendly if possible, but is flexible for a "
        "good spot. Italian near the office usually covers vegetarian pretty "
        "well too."},

    {"delay": 3.0, "from": ALEX, "to": BROADCAST, "kind": "chat", "message":
        "Italian, near the office, mid-range, vegetarian-friendly, Friday "
        "6:30 PM. That checks every box raised so far. Sending the invite "
        "now."},

    {"delay": 1.5, "from": ALEX, "to": BROADCAST, "kind": "consensus", "candidate": "friday_1830"},

    {"delay": 2.0, "from": JORDAN, "to": BROADCAST, "kind": "chat", "message":
        "Confirmed on Jordan's end. See everyone Friday."},

    {"delay": 1.5, "from": SAM, "to": BROADCAST, "kind": "chat", "message":
        "Confirmed for Sam too. See you then!"},
]


def make_payload(entry: dict) -> dict:
    sender = entry["from"]
    payload: dict = {"name": NAMES[sender]}

    if entry["kind"] == "chat":
        payload["message"] = entry["message"]

    elif entry["kind"] == "proposal":
        cand_id = entry["candidate"]
        payload["proposal"] = CANDIDATES[cand_id]
        score = TIME_SCORES.get(sender, {}).get(cand_id)
        if score is not None:
            payload["score"] = score

    elif entry["kind"] == "consensus":
        cand_id = entry["candidate"]
        payload["consensus"] = {**CANDIDATES[cand_id], "details": CONSENSUS_DETAILS}

    return payload


def envelope(entry: dict) -> str:
    return json.dumps({
        "from": entry["from"],
        "to": entry["to"],
        "payload": make_payload(entry),
    })


def describe(entry: dict) -> str:
    sender = NAMES[entry["from"]]
    target = NAMES.get(entry["to"], "everyone") if entry["to"] else "everyone"
    if entry["kind"] == "chat":
        return f"[{sender} -> {target}] {entry['message']}"
    if entry["kind"] == "proposal":
        cand = CANDIDATES[entry["candidate"]]
        score = TIME_SCORES.get(entry["from"], {}).get(entry["candidate"])
        score_str = f", score {score}" if score is not None else ""
        return f"[{sender} -> {target}] proposal: {cand['label']}{score_str}"
    if entry["kind"] == "consensus":
        cand = CANDIDATES[entry["candidate"]]
        return f"[{sender} -> {target}] CONSENSUS: {cand['label']}"
    return f"[{sender} -> {target}] {entry}"


async def main():
    parser = argparse.ArgumentParser(
        description="Play back a natural-language negotiation between fixture characters."
    )
    parser.add_argument("--room", default=DEFAULT_ROOM, help="Room id to connect into")
    parser.add_argument("--host", default=HOST, help="server.py host:port")
    args = parser.parse_args()

    print(f"Connecting {len(NAMES)} fixture participants to room '{args.room}'...")

    sockets: dict[str, websockets.WebSocketClientProtocol] = {}
    listener_tasks = []

    async def listen(client_id: str, ws: websockets.WebSocketClientProtocol):
        try:
            async for raw in ws:
                data = json.loads(raw)
                payload = data.get("payload", {})
                if isinstance(payload, dict) and "message" in payload:
                    print(f"  [{NAMES.get(client_id, client_id)} heard] "
                          f"{payload.get('name', data['from'])}: {payload['message']}")
        except websockets.exceptions.ConnectionClosed:
            pass

    try:
        for client_id in NAMES:
            uri = f"ws://{args.host}/ws/{args.room}/{client_id}"
            ws = await websockets.connect(uri)
            sockets[client_id] = ws
            listener_tasks.append(asyncio.create_task(listen(client_id, ws)))
            print(f"  {NAMES[client_id]} ({client_id}) connected")

        await asyncio.sleep(1.0)

        for entry in SCRIPT:
            await asyncio.sleep(entry["delay"])
            print(describe(entry))
            await sockets[entry["from"]].send(envelope(entry))

        await asyncio.sleep(2.0)

    finally:
        for task in listener_tasks:
            task.cancel()
        for ws in sockets.values():
            await ws.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
