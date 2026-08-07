# server.py
#
# Protocol-agnostic message bus.
#
# The server has no concept of roles among participants, no "coordinator"
# entity, and no message-type awareness. It is a message highway with two
# kinds of connections:
#
#   - Participants (`/ws/{room_id}/{client_id}`)
#       Equal peers. Can send and receive. Routed by the `to` field:
#         - `to` is a specific client_id  -> deliver directly to that
#           participant only.
#         - `to` is omitted / null / "*"  -> broadcast to every other
#           participant in the room.
#       Participants never know observers exist -- observer ids are never
#       resolvable as a `to` target.
#
#   - Observers (`/observe/{room_id}/{client_id}`)
#       Read-only. Never send traffic into the system. Every envelope that
#       the server actually dispatches to a participant -- direct,
#       broadcast, or an error frame -- is also mirrored to every observer
#       in the room, verbatim. Detaching all observers changes nothing
#       about how participants communicate; it only removes visibility.
#       This is the dashboard's sole way of seeing the system.
#
# `payload` is never inspected or mutated. Every envelope actually
# dispatched to a participant (direct, broadcast, or error) is mirrored to
# observers exactly once -- a broadcast to N participants is one mirror
# copy, not N, even though it fans out to N sockets. On successful
# delivery, nothing is sent back to the sender (messages are assumed
# delivered). On failure,
# the server sends one error envelope back down the sender's own socket,
# using the same envelope shape as everything else -- and that error frame
# is mirrored to observers too, since it's still real traffic on the bus.
#
# Participant join/leave is also announced -- a factual presence report,
# broadcast to other participants and mirrored to observers, the same way
# as any other traffic. Observer presence is never announced to anyone;
# observers stay invisible, even to each other.

import json
import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("convene.server")

app = FastAPI()

BROADCAST_SENTINEL = "*"
SERVER_SENDER_ID = "_server"


class Room:
    """A room's participant and observer connections.

    Kept as two separate pools -- not one dict with a "role" flag -- so
    that observers are structurally unreachable as a `to` target. There's
    no branch in the routing logic that could accidentally address an
    observer; their ids simply aren't in the pool that `to` is resolved
    against.
    """

    def __init__(self) -> None:
        self.participants: dict[str, WebSocket] = {}
        self.observers: dict[str, WebSocket] = {}

    def is_empty(self) -> bool:
        return not self.participants and not self.observers


rooms: dict[str, Room] = {}


def get_room(room_id: str) -> Room:
    return rooms.setdefault(room_id, Room())


async def _safe_send(websocket: WebSocket, envelope: dict) -> None:
    """Send, swallowing failures so one dead socket can't disrupt anything
    else. Used for observer mirrors and presence fan-out, where the rest
    of the system must keep working regardless of one recipient's health."""
    try:
        await websocket.send_text(json.dumps(envelope))
    except Exception:
        logger.exception("failed to send to a socket (mirror or delivery)")


async def mirror_to_observers(room: Room, envelope: dict) -> None:
    """Copy an envelope, verbatim, to every observer in the room.

    Iterates a snapshot -- an observer connecting/disconnecting concurrently
    (a coroutine yields on every `await`, and another connection handler can
    run in between) would otherwise mutate room.observers mid-iteration and
    raise "dictionary changed size during iteration"."""
    for observer_ws in list(room.observers.values()):
        await _safe_send(observer_ws, envelope)


async def _send_to_participant(target_ws: WebSocket, envelope: dict) -> None:
    """Raw delivery to one participant socket. No mirroring -- callers are
    responsible for mirroring exactly once per envelope, even when an
    envelope fans out to multiple participants (broadcast)."""
    await target_ws.send_text(json.dumps(envelope))


async def dispatch(room: Room, target_ws: WebSocket, envelope: dict) -> None:
    """Deliver an envelope to a single participant and mirror it to
    observers once. Use this for direct messages and error frames --
    anything where exactly one participant receives the envelope."""
    await _send_to_participant(target_ws, envelope)
    await mirror_to_observers(room, envelope)


async def dispatch_broadcast(room: Room, target_wss: list[WebSocket], envelope: dict) -> None:
    """Deliver one envelope to many participants (broadcast fan-out), but
    mirror to observers exactly once for the whole broadcast -- not once
    per recipient. This is the single choke point for broadcasts,
    specifically to avoid the bug where an observer sees N-1 copies of a
    broadcast to N participants."""
    for target_ws in target_wss:
        await _send_to_participant(target_ws, envelope)
    await mirror_to_observers(room, envelope)


async def send_error(room: Room, websocket: WebSocket, to: str | None, reason: str, detail: str = "") -> None:
    """Send an error envelope back down the sender's own socket, and
    mirror it to observers like any other traffic."""
    envelope = {
        "from": SERVER_SENDER_ID,
        "to": to,
        "payload": {"error": reason, "detail": detail},
    }
    logger.info("error -> %s: %s (%s)", to, reason, detail)
    await dispatch(room, websocket, envelope)


async def broadcast_presence_event(
    room: Room,
    room_id: str,
    event: str,
    client_id: str,
    exclude_client_id: str | None = None,
) -> None:
    """Notify every other participant, and every observer, that a
    participant joined or left.

    This is purely a factual report -- the server is not deciding
    anything, just announcing a membership change it already observed.
    Only ever sent for *participant* presence. Observers are invisible by
    design, even to each other -- no event is ever emitted for an
    observer connecting or disconnecting.

    Mirrors to observers directly, rather than only as a side effect of
    `dispatch()` on a participant send -- otherwise a "last participant
    left" event would never reach observers, since there'd be no
    remaining participant to dispatch to.
    """
    envelope = {
        "from": SERVER_SENDER_ID,
        "to": None,
        "payload": {"event": event, "client_id": client_id, "room_id": room_id},
    }
    logger.info("presence -> room %s: %s %s", room_id, client_id, event)

    # Snapshot before iterating -- see mirror_to_observers() for why: a
    # concurrent connect/disconnect can mutate room.participants between
    # awaits inside this loop.
    for cid, ws in list(room.participants.items()):
        if cid == exclude_client_id:
            continue
        await _safe_send(ws, envelope)

    await mirror_to_observers(room, envelope)


async def deliver(room: Room, sender_id: str, envelope: dict) -> None:
    """Route a single envelope from a participant based on its `to` field.
    `to` is only ever resolved against `room.participants` -- observers
    are not addressable."""
    sender_ws = room.participants[sender_id]
    to = envelope.get("to")

    # Direct message
    if to and to != BROADCAST_SENTINEL:
        target_ws = room.participants.get(to)
        if target_ws is None:
            await send_error(
                room, sender_ws, sender_id, "recipient_not_found",
                f"client_id '{to}' not in room",
            )
            return

        await dispatch(room, target_ws, envelope)
        return

    # Broadcast to every other participant in the room
    recipients = [ws for cid, ws in room.participants.items() if cid != sender_id]
    if not recipients:
        await send_error(
            room, sender_ws, sender_id, "room_empty",
            "no other participants in room to broadcast to",
        )
        return

    await dispatch_broadcast(room, recipients, envelope)


@app.websocket("/ws/{room_id}/{client_id}")
async def participant_endpoint(websocket: WebSocket, room_id: str, client_id: str):
    await websocket.accept()

    room = get_room(room_id)

    if client_id in room.participants:
        # Refuse the new connection rather than silently overwriting the
        # dict entry. Overwriting would orphan the FIRST connection: its
        # socket would stay open, but `room.participants[client_id]`
        # would now point at the second socket, so nothing routed
        # afterward (broadcasts, direct messages, anything) would ever
        # reach the first one again -- a confusing, silent failure mode.
        # The existing connection is left completely untouched.
        logger.warning(
            "rejecting duplicate connection for client_id %s in room %s "
            "(an existing connection is already active)",
            client_id, room_id,
        )
        await _safe_send(websocket, {
            "from": SERVER_SENDER_ID,
            "to": client_id,
            "payload": {
                "error": "duplicate_client_id",
                "detail": f"client_id '{client_id}' already has an active connection in room '{room_id}'",
            },
        })
        await websocket.close()
        return

    room.participants[client_id] = websocket
    logger.info("participant %s connected to room %s", client_id, room_id)

    await broadcast_presence_event(
        room, room_id, "participant_joined", client_id, exclude_client_id=client_id,
    )

    try:
        while True:
            raw = await websocket.receive_text()

            try:
                envelope = json.loads(raw)
            except json.JSONDecodeError:
                await send_error(
                    room, websocket, client_id, "malformed_envelope",
                    "message was not valid JSON",
                )
                continue

            sender = envelope.get("from")
            if not sender:
                await send_error(
                    room, websocket, client_id, "malformed_envelope",
                    "envelope missing 'from'",
                )
                continue

            if sender != client_id:
                await send_error(
                    room, websocket, client_id, "malformed_envelope",
                    f"'from' ({sender}) does not match connection client_id ({client_id})",
                )
                continue

            logger.info(
                "%s -> %s in room %s: %s",
                client_id, envelope.get("to") or "*", room_id, raw,
            )

            await deliver(room, client_id, envelope)

    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("unexpected error on participant connection %s/%s", room_id, client_id)
    finally:
        logger.info("participant %s disconnected from room %s", client_id, room_id)
        room.participants.pop(client_id, None)
        await broadcast_presence_event(room, room_id, "participant_left", client_id)
        if room.is_empty():
            rooms.pop(room_id, None)


@app.websocket("/observe/{room_id}/{client_id}")
async def observer_endpoint(websocket: WebSocket, room_id: str, client_id: str):
    """Read-only connection. Observers receive a mirror of every envelope
    dispatched to participants in this room (including presence events),
    and never send anything into the system. Any inbound content is a
    contract violation -- logged and dropped, never routed. Observer
    connects/disconnects are never announced to anyone, including other
    observers."""
    await websocket.accept()

    room = get_room(room_id)

    if client_id in room.observers:
        # Same reasoning as the participant endpoint above: refuse rather
        # than silently overwrite and orphan the existing connection.
        logger.warning(
            "rejecting duplicate observer connection for client_id %s in room %s "
            "(an existing connection is already active)",
            client_id, room_id,
        )
        await _safe_send(websocket, {
            "from": SERVER_SENDER_ID,
            "to": client_id,
            "payload": {
                "error": "duplicate_client_id",
                "detail": f"client_id '{client_id}' already has an active observer connection in room '{room_id}'",
            },
        })
        await websocket.close()
        return

    room.observers[client_id] = websocket

    logger.info("observer %s attached to room %s", client_id, room_id)

    try:
        while True:
            raw = await websocket.receive_text()
            logger.warning(
                "observer %s in room %s sent data (ignored, observers are read-only): %s",
                client_id, room_id, raw,
            )

    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("unexpected error on observer connection %s/%s", room_id, client_id)
    finally:
        logger.info("observer %s detached from room %s", client_id, room_id)
        room.observers.pop(client_id, None)
        if room.is_empty():
            rooms.pop(room_id, None)

